using System.Buffers.Binary;
using System.Diagnostics;
using System.Globalization;
using System.IO.Compression;
using System.Text;

namespace InnerDesk;

/// <summary>Экран гостя в памяти, без окна. Снимок в PNG; место хозяина на нём тёмно-синее.</summary>
public sealed class Picture(int w, int h) : Screen.ISurface
{
    private readonly uint[] _p = new uint[w * h];
    public int W => w; public int H => h;
    public Lock Gate { get; } = new();
    public Span<uint> Pixels => _p; public int Stride => w; public int Height => h;
    public void Touch(int x, int y, int ww, int hh) { }

    /// <summary>Прозрачна ли точка: там видно хозяина.</summary>
    public bool Clear(int x, int y) => x < w && y < h && _p[y * w + x] == 0;

    public void Save(string path)
    {
        var raw = new byte[(w * 3 + 1) * h];
        lock (Gate)
            for (int y = 0, i = 0; y < h; y++) { raw[i++] = 0; for (var x = 0; x < w; x++) { var c = _p[y * w + x]; if (c == 0) c = 0x102040; raw[i++] = (byte)(c >> 16); raw[i++] = (byte)(c >> 8); raw[i++] = (byte)c; } }
        using var f = File.Create(path);
        f.Write([137, 80, 78, 71, 13, 10, 26, 10]);
        void Part(string name, byte[] body)
        {
            byte[] all = [.. Encoding.ASCII.GetBytes(name), .. body];
            Span<byte> n = stackalloc byte[4];
            BinaryPrimitives.WriteInt32BigEndian(n, body.Length); f.Write(n);
            f.Write(all);
            var crc = 0xFFFFFFFF; foreach (var b in all) { crc ^= b; for (var k = 0; k < 8; k++) crc = (crc & 1) != 0 ? crc >> 1 ^ 0xEDB88320 : crc >> 1; }
            BinaryPrimitives.WriteUInt32BigEndian(n, ~crc); f.Write(n);
        }
        static byte[] B(int v) => [(byte)(v >> 24), (byte)(v >> 16), (byte)(v >> 8), (byte)v];
        Part("IHDR", [.. B(w), .. B(h), 8, 2, 0, 0, 0]);
        using var m = new MemoryStream();
        using (var z = new ZLibStream(m, CompressionLevel.Fastest, true)) z.Write(raw);
        Part("IDAT", m.ToArray());
        Part("IEND", []);
    }
}

/// <summary>
/// Гость без окна, для проверок: шаги через «;».
/// pointer | wait 5 | open app.hello | move x y | click x y | dbl x y | right x y | down x y | up x y | type текст | key enter | shot a.png | place | size 1280 720
/// </summary>
public sealed class Headless(Guest guest, int w, int h)
{
    private readonly Stopwatch _clock = Stopwatch.StartNew();
    private (int W, int H) _size = (w, h);
    private int _down;
    public Picture? Picture { get; private set; }
    public double Seconds => _clock.Elapsed.TotalSeconds;
    /// <summary>Вызывается каждые 5 мс.</summary>
    public Action? Tick { get; set; }
    /// <summary>Свой шаг: слово и остаток строки. true: понятен.</summary>
    public Func<string, string, bool>? Own { get; set; }

    /// <summary>false: гость не поздоровался.</summary>
    public bool Start(double seconds = 90)
    {
        guest.Screen.Resized += (x, y) => Picture = new Picture(x, y);
        guest.Screen.Surface = () => Picture;
        guest.Start();
        while (!guest.Ready && !guest.Failed && Seconds < seconds) Wait(.05);
        return guest.Ready;
    }

    public void Wait(double s) { for (var to = Seconds + s; Seconds < to && !guest.Failed;) { guest.Update(_size.W, _size.H); Tick?.Invoke(); Thread.Sleep(5); } }
    private void Mouse(int x, int y, int b) { guest.Screen.Mouse(x, y, b); Wait(.04); }
    private void Click(int x, int y, int b) { Mouse(x, y, 0); Mouse(x, y, b); Mouse(x, y, 0); }

    public void Do(string steps)
    {
        foreach (var step in steps.Split(';', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries))
        {
            if (guest.Failed) return;
            var word = step.Split(' ', 2);
            var rest = word.Length > 1 ? word[1] : "";
            (int X, int Y) At() { var p = rest.Split(' '); return (int.Parse(p[0]), int.Parse(p[1])); }
            switch (word[0])
            {
                case "wait": Wait(double.Parse(rest, CultureInfo.InvariantCulture)); break;
                // Какой указатель просит гость: размер, точка и отпечаток формы. pointer a.rgba: ещё и точки в файл.
                case "pointer":
                    Console.WriteLine(guest.Screen.Hand is { } p ? $"указатель {p.W}x{p.H} точка {p.X},{p.Y} форма {Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(p.Rgba))[..8]}" : "указателя нет");
                    if (rest != "" && guest.Screen.Hand is { } seen) File.WriteAllBytes(rest, seen.Rgba);
                    break;
                case "move": Mouse(At().X, At().Y, _down); break;
                case "down": Mouse(At().X, At().Y, 0); Mouse(At().X, At().Y, _down = 1); break;
                case "up": Mouse(At().X, At().Y, _down = 0); break;
                case "click": Click(At().X, At().Y, 1); break;
                case "dbl": Click(At().X, At().Y, 1); Click(At().X, At().Y, 1); break;
                case "right": Click(At().X, At().Y, 4); break;
                case "size": _size = At(); Wait(1); break;
                case "key" when rest.StartsWith("ctrl+"): guest.Key(0x1D, true); guest.Type(rest[5..]); guest.Key(0x1D, false); break;
                case "key": guest.Press(rest switch { "enter" => 0x1C, "tab" => 0x0F, "esc" => 0x01, "back" => 0x0E, _ => Convert.ToInt32(rest, 16) }); break;
                case "type": guest.Type(rest); break;
                case "shot": Picture?.Save(rest); Console.WriteLine($"{Seconds:0.0} с: снимок {rest}, {Picture?.W}x{Picture?.H}"); break;
                default: if (Own?.Invoke(word[0], rest) != true) Console.WriteLine($"шаг «{step}» не понятен"); break;
            }
        }
    }
}
