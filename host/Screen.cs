using System.Buffers.Binary;
using System.Net.Sockets;
using System.Numerics;
using System.Runtime.InteropServices;
using System.Text;

namespace InnerDesk;

/// <summary>
/// Экран, клавиатура и мышь виртуальной машины по протоколу RFB (VNC) через сокет в папке хозяина, без сети.
/// Точки складывает в чужой буфер: Resized просит его, Painted говорит, что изменилось.
/// </summary>
public sealed class Screen(string path, uint key) : IDisposable
{
    private const int Raw = 0, Size = -223, FullSize = -308, Scancodes = -258, Pointer = -239, SoftPointer = -314;
    private Socket? _socket;
    private NetworkStream? _stream;
    private readonly Lock _write = new();
    private int _w, _h, _layoutId;
    private bool _canSize, _canScan;
    private volatile bool _stop;

    /// <summary>Приёмник точек: буфер, его ширина и замок.</summary>
    public interface ISurface { Lock Gate { get; } Span<uint> Pixels { get; } int Stride { get; } int Height { get; } void Touch(int x, int y, int w, int h); }
    /// <summary>Машина сменила размер экрана. Вызывается из потока экрана.</summary>
    public event Action<int, int>? Resized;
    /// <summary>Форма указателя мыши: гость сам его не рисует, это дело окна. Точки RGBA, X и Y: какая из них указывает.</summary>
    public sealed record Pointing(int W, int H, int X, int Y, byte[] Rgba);
    /// <summary>Какой указатель просит гость сейчас: стрелка, рука, стрелки у края окна. null: ещё не сказал.</summary>
    public Pointing? Hand { get; private set; }
    public Func<ISurface?> Surface { get; set; } = () => null;
    public (int W, int H) Now => (_w, _h);
    /// <summary>Сколько прямоугольников пришло: по нему видно, что экран живёт.</summary>
    public long Updates { get; private set; }

    /// <summary>Читает экран, пока сокет открыт. Блокирует поток.</summary>
    public void Run()
    {
        _socket = new Socket(AddressFamily.Unix, SocketType.Stream, ProtocolType.Unspecified) { ReceiveBufferSize = 4 << 20 };
        _socket.Connect(new UnixDomainSocketEndPoint(path));
        _stream = new NetworkStream(_socket, false);
        var s = new BufferedStream(_stream, 1 << 18);
        Greet(s);
        while (!_stop) Message(s);
    }

    private static byte[] Read(Stream s, int n) { var b = new byte[n]; s.ReadExactly(b); return b; }
    private static int U16(Stream s) => BinaryPrimitives.ReadUInt16BigEndian(Read(s, 2));
    private static int I32(Stream s) => BinaryPrimitives.ReadInt32BigEndian(Read(s, 4));

    private void Greet(Stream s)
    {
        if (!Encoding.ASCII.GetString(Read(s, 12)).StartsWith("RFB 003.")) throw new IOException("это не экран машины");
        Send("RFB 003.008\n"u8);
        var n = s.ReadByte();
        if (n <= 0 || !Read(s, n).Contains((byte)1)) throw new IOException("экран машины требует пароль");
        Send([1]);
        if (I32(s) != 0) throw new IOException("экран машины не пустил");
        Send([1]);
        (_w, _h) = (U16(s), U16(s));
        Read(s, 16);
        Read(s, I32(s));
        // 32 бита, B8G8R8X8: так точки лежат в самой машине, пересчитывать их ей не нужно.
        Send([0, 0, 0, 0, 32, 24, 0, 1, 0, 255, 0, 255, 0, 255, 16, 8, 0, 0, 0, 0]);
        int[] can = [Raw, SoftPointer, Pointer, FullSize, Size, Scancodes];
        var b = new byte[4 + can.Length * 4];
        b[0] = 2; b[3] = (byte)can.Length;
        for (var i = 0; i < can.Length; i++) BinaryPrimitives.WriteInt32BigEndian(b.AsSpan(4 + i * 4), can[i]);
        Send(b);
        Resized?.Invoke(_w, _h);
        Want(false);
    }

    private void Want(bool changes) { Span<byte> b = [3, (byte)(changes ? 1 : 0), 0, 0, 0, 0, (byte)(_w >> 8), (byte)_w, (byte)(_h >> 8), (byte)_h]; Send(b); }

    private void Message(Stream s)
    {
        switch (s.ReadByte())
        {
            case 0:
                s.ReadByte();
                var full = false;
                for (var n = U16(s); n > 0; n--) full |= Rect(s);
                Updates++;
                Want(!full);
                break;
            case 1: Read(s, 3); Read(s, U16(s) * 6); break;
            case 2: break;
            case 3: Read(s, 3); Read(s, Math.Clamp(I32(s), 0, 1 << 20)); break;
            case -1: throw new IOException("экран машины закрылся");
            case var x: throw new IOException($"непонятное сообщение экрана: {x}");
        }
    }

    /// <summary>true: размер сменился, нужен весь экран.</summary>
    private bool Rect(Stream s)
    {
        int x = U16(s), y = U16(s), w = U16(s), h = U16(s), kind = I32(s);
        switch (kind)
        {
            case Raw: Paint(s, x, y, w, h); return false;
            case Scancodes: _canScan = true; return false;
            // Указатель с прозрачностью: своё сжатие внутри, просим только несжатый.
            case SoftPointer:
                if (I32(s) is var inside and not Raw) throw new IOException($"непонятный указатель экрана: {inside}");
                if (Small(w, h)) Hand = new(w, h, x, y, Soft(Read(s, w * h * 4)));
                return false;
            case Pointer:
                if (Small(w, h)) { var dots = Read(s, w * h * 4); Hand = new(w, h, x, y, Hard(dots, Read(s, (w + 7) / 8 * h), w)); }
                return false;
            case Size or FullSize:
                if (kind == FullSize) { var n = s.ReadByte(); Read(s, 3); for (var i = 0; i < n; i++) { var one = Read(s, 16); if (i == 0) _layoutId = BinaryPrimitives.ReadInt32BigEndian(one); } _canSize = true; }
                // y != 0: отказ в просьбе о размере.
                if (kind == FullSize && y != 0 || (w, h) == (_w, _h)) return false;
                (_w, _h) = (w, h);
                Resized?.Invoke(w, h);
                return true;
            default: throw new IOException($"непонятный прямоугольник экрана: {kind}");
        }
    }

    /// <summary>Пустой указатель пропускаем: прежняя форма лучше, чем никакой.</summary>
    private static bool Small(int w, int h) => w > 512 || h > 512 ? throw new IOException($"указатель экрана слишком велик: {w}x{h}") : w > 0 && h > 0;

    /// <summary>BGRA, где цвет уже умножен на прозрачность, в обычные RGBA.</summary>
    public static byte[] Soft(byte[] p)
    {
        for (var i = 0; i < p.Length; i += 4)
        {
            var (b, g, r, a) = (p[i], p[i + 1], p[i + 2], p[i + 3]);
            byte Full(byte c) => a == 0 ? (byte)0 : (byte)Math.Min(255, (c * 255 + a / 2) / a);
            (p[i], p[i + 1], p[i + 2]) = (Full(r), Full(g), Full(b));
        }
        return p;
    }

    /// <summary>BGRX и маска по биту на точку в RGBA.</summary>
    public static byte[] Hard(byte[] p, byte[] mask, int w)
    {
        for (int i = 0, row = (w + 7) / 8; i < p.Length / 4; i++)
        {
            var on = (mask[i / w * row + i % w / 8] & 0x80 >> i % w % 8) != 0;
            (p[i * 4], p[i * 4 + 2], p[i * 4 + 3]) = (p[i * 4 + 2], p[i * 4], on ? (byte)255 : (byte)0);
        }
        return p;
    }

    private void Paint(Stream s, int x, int y, int w, int h)
    {
        if (w == 0 || h == 0) return;
        var line = new uint[w];
        var bytes = MemoryMarshal.AsBytes(line.AsSpan());
        var to = Surface();
        for (var i = 0; i < h; i++)
        {
            s.ReadExactly(bytes);
            Cut(line, key);
            if (to is null || y + i >= to.Height || x + w > to.Stride) continue;
            lock (to.Gate) line.CopyTo(to.Pixels[((y + i) * to.Stride + x)..]);
        }
        if (to is not null) lock (to.Gate) to.Touch(x, y, w, h);
    }

    /// <summary>Точка цвета-ключа становится прозрачной, остальные непрозрачными.</summary>
    public static void Cut(Span<uint> line, uint key)
    {
        const uint solid = 0xFF000000;
        var i = 0;
        if (Vector.IsHardwareAccelerated)
        {
            var (k, a) = (new Vector<uint>(key & ~solid), new Vector<uint>(solid));
            for (; i + Vector<uint>.Count <= line.Length; i += Vector<uint>.Count)
            {
                var v = new Vector<uint>(line[i..]);
                var rgb = Vector.AndNot(v, a);
                Vector.ConditionalSelect(Vector.Equals(rgb, k), Vector<uint>.Zero, rgb | a).CopyTo(line[i..]);
            }
        }
        for (; i < line.Length; i++) line[i] = (line[i] & ~solid) == (key & ~solid) ? 0 : line[i] | solid;
    }

    private void Send(ReadOnlySpan<byte> b)
    {
        if (_stream is not { } s) return;
        try { lock (_write) s.Write(b); } catch (Exception e) when (e is IOException or ObjectDisposedException) { }
    }

    /// <summary>Попросить другой размер. Машина ответит, когда перестроится.</summary>
    public void Resize(int w, int h)
    {
        if (!_canSize || w <= 0 || h <= 0) return;
        var b = new byte[24];
        b[0] = 251; b[6] = 1;
        BinaryPrimitives.WriteUInt16BigEndian(b.AsSpan(2), (ushort)w); BinaryPrimitives.WriteUInt16BigEndian(b.AsSpan(4), (ushort)h);
        BinaryPrimitives.WriteInt32BigEndian(b.AsSpan(8), _layoutId);
        BinaryPrimitives.WriteUInt16BigEndian(b.AsSpan(16), (ushort)w); BinaryPrimitives.WriteUInt16BigEndian(b.AsSpan(18), (ushort)h);
        Send(b);
    }

    /// <summary>buttons: 1 левая, 2 средняя, 4 правая, 8 и 16 колесо вверх и вниз.</summary>
    public void Mouse(int x, int y, int buttons)
    {
        (x, y) = (Math.Clamp(x, 0, Math.Max(0, _w - 1)), Math.Clamp(y, 0, Math.Max(0, _h - 1)));
        Send([5, (byte)buttons, (byte)(x >> 8), (byte)x, (byte)(y >> 8), (byte)y]);
    }

    /// <summary>code: номер клавиши Windows (набор 1, 0x100 у дополнительных). Раскладкой ведает сама машина.</summary>
    public void Key(int code, bool down)
    {
        if (!_canScan || code <= 0) return;
        var b = new byte[12];
        b[0] = 255; b[3] = (byte)(down ? 1 : 0);
        BinaryPrimitives.WriteInt32BigEndian(b.AsSpan(8), code & 0x7F | ((code & 0x100) != 0 ? 0x80 : 0));
        Send(b);
    }

    public void Dispose() { _stop = true; _stream?.Dispose(); _socket?.Dispose(); }
}
