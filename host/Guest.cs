using System.Diagnostics;
using System.Net.Sockets;
using System.Text.Json;

namespace InnerDesk;

/// <param name="Rules">Файл: память, ядра и список разрешённых вызовов.</param>
/// <param name="Disk">Диск пользователя, создаётся сам.</param>
/// <param name="Run">Папка для сокетов и журнала Linux.</param>
/// <param name="Log">Журнал моста.</param>
/// <param name="Probe">Имя программы из /opt/innerdesk/python, которую запустить сразу: для проверок.</param>
public sealed record GuestOptions(GuestFiles Files, string Rules, string Disk, string Run, string Log, string Probe = "");

/// <summary>Что нужно на диске, чтобы гость запустился.</summary>
public sealed record GuestFiles(string Bridge, string Qemu, string Image)
{
    /// <summary>Ищет по порядку в названных папках. null и причина: чего-то нет.</summary>
    public static GuestFiles? Find(IEnumerable<string> places, out string missing)
    {
        var exe = OperatingSystem.IsWindows() ? ".exe" : "";
        var all = places.ToArray();
        string? Look(IEnumerable<string> files) => files.FirstOrDefault(File.Exists);
        var image = Look(all.Select(p => Path.Combine(p, "bzImage")));
        var qemu = Look([.. all.Select(p => Path.Combine(p, "qemu", "qemu-system-x86_64" + exe)), .. OperatingSystem.IsWindows() ? [] : new[] { "/usr/bin/qemu-system-x86_64" }]);
        var bridge = Look(all.Select(p => Path.Combine(p, "innerdesk-bridge" + exe)));
        missing = image is null ? "образ" : qemu is null ? "QEMU" : bridge is null ? "мост" : "";
        return missing == "" ? new(bridge!, Path.GetDirectoryName(qemu)!, Path.GetDirectoryName(image)!) : null;
    }
}

/// <summary>
/// Linux внутри программы: запускает мост, держит экран и канал. О рисовании не знает: точки складывает в чужой буфер (Surface),
/// вопросы гостя отдаёт в Asked. Всё, кроме Surface и Resized, вызывать из одного потока.
/// </summary>
public sealed class Guest : IDisposable
{
    private readonly GuestOptions _o;
    private readonly Stopwatch _clock = Stopwatch.StartNew();
    private readonly List<Func<Question, bool>> _parts = [];
    private readonly HashSet<int> _held = [];
    private Process? _bridge;
    private (int W, int H) _asked;
    private double _askAt;
    private volatile bool _stopping;
    private string _last = "";

    public Screen Screen { get; }
    public Channel Channel { get; }
    /// <summary>Служба гостя на связи.</summary>
    public bool Ready { get; private set; }
    public bool Failed { get; private set; }
    public string Why { get; private set; } = "";
    public int Pid => _bridge is { HasExited: false } p ? p.Id : 0;
    public bool Started => _bridge is not null;
    /// <summary>Вопрос, который не разобрали встроенные части. Ответить можно позже, по номеру.</summary>
    public Action<Question>? Asked { get; set; }
    public event Action? Woke;

    public Guest(GuestOptions o, uint key)
    {
        _o = o;
        (Screen, Channel) = (new Screen(Path.Combine(o.Run, "screen.sock"), key), new Channel(Path.Combine(o.Run, "host.sock")));
    }

    /// <summary>Часть, которая сама отвечает на свои вопросы: загрузка, транслятор. true: ответила.</summary>
    public void Use(Func<Question, bool> part) => _parts.Add(part);

    public void Start()
    {
        if (Started || Failed) return;
        Directory.CreateDirectory(_o.Run);
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(_o.Log))!);
        // Ввод моста держит эта программа: закрылась или упала, и он сам сохраняет диск и выключает гостя.
        var info = new ProcessStartInfo(_o.Files.Bridge) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true };
        foreach (var a in new[] { "--rules", _o.Rules, "--qemu", _o.Files.Qemu, "--image", _o.Files.Image, "--data", _o.Disk, "--run", _o.Run }) info.ArgumentList.Add(a);
        info.Environment["INNERDESK_ZONE"] = ((int)DateTimeOffset.Now.Offset.TotalMinutes).ToString();
        info.Environment["INNERDESK_RUN"] = _o.Probe;
        try { _bridge = Process.Start(info)!; }
        catch (Exception e) when (e is System.ComponentModel.Win32Exception or IOException) { Fail("мост не запускается: " + e.Message); return; }
        StreamWriter? log = null;
        try { log = new StreamWriter(new FileStream(_o.Log, FileMode.Create, FileAccess.Write, FileShare.ReadWrite)) { AutoFlush = true }; } catch (IOException) { }
        var gate = new Lock();
        async Task Copy(StreamReader from)
        {
            // Две жалобы QEMU на процессор Windows: на работу не влияют, а в журнале выглядят поломкой.
            while (await from.ReadLineAsync() is { } line) if (!line.Contains("support requested feature") && !line.Contains("Failed to set register 00002095")) lock (gate) { if (line.StartsWith("ошибка: ")) _last = line[8..]; try { log?.WriteLine(line); } catch (IOException) { } }
        }
        _ = Task.WhenAll(Copy(_bridge.StandardOutput), Copy(_bridge.StandardError)).ContinueWith(_ => log?.Dispose());
        void Work(string name, Action act) => new Thread(() => Keep(act)) { IsBackground = true, Name = name }.Start();
        Work("innerdesk.screen", Screen.Run);
        Work("innerdesk.channel", Channel.Run);
    }

    /// <summary>Сокеты появляются не сразу. Оборвалась связь уже во время работы: гостя больше нет.</summary>
    private void Keep(Action work)
    {
        for (var from = _clock.Elapsed.TotalSeconds; !_stopping;)
            try { work(); if (!_stopping) Fail("машина закрылась"); return; }
            catch (SocketException) when (!_stopping && _bridge is { HasExited: false } && _clock.Elapsed.TotalSeconds - from < 180) { Thread.Sleep(30); }
            catch (Exception e) when (e is IOException or SocketException or ObjectDisposedException or JsonException) { if (!_stopping) Fail(_last != "" ? _last : e.Message); return; }
    }

    private void Fail(string why) { if (!Failed) (Why, Failed, Ready) = (why, true, false); }

    /// <summary>Каждый кадр. w и h: размер окна программы, экран гостя следует за ним.</summary>
    public void Update(int w, int h)
    {
        if (!Started || Failed) return;
        var now = _clock.Elapsed.TotalSeconds;
        // Окно тянут мышью: размер гостя меняем, когда он устоялся.
        if ((w, h) != _asked) (_asked, _askAt) = ((w, h), now + .25);
        if (_askAt > 0 && now > _askAt && Ready) { _askAt = 0; if (Screen.Now != _asked) { Screen.Resize(w, h); Tell("screen", new { w, h }); } }
        while (Channel.TryRead(out var q))
            if (q.Op == "hello") { Ready = true; _askAt = now; Answer(q.Id, new { w, h }); Woke?.Invoke(); }
            else if (_parts.Any(p => p(q))) { }
            else if (Asked is { } act) act(q);
            else Refuse(q.Id, "программа ещё не готова");
    }

    public void Answer(long id, object? ok) => Channel.Answer(id, ok);
    public void Refuse(long id, string why) => Channel.Refuse(id, why);
    /// <summary>Событие для программ гостя. Пройдёт только названное в списке правил.</summary>
    public void Tell(string name, object? data) { if (Ready) Channel.Tell(name, data); }

    /// <summary>Клавиша по номеру Windows. Отпускание уходит, только если гость видел нажатие.</summary>
    public void Key(int code, bool down)
    {
        if (down) _held.Add(code); else if (!_held.Remove(code)) return;
        Screen.Key(code, down);
    }

    public void Press(int code) { Screen.Key(code, true); Thread.Sleep(8); Screen.Key(code, false); Thread.Sleep(8); }

    /// <summary>Набирает текст клавишами, раскладка США: для проверок. Ждёт по 16 мс на знак.</summary>
    public void Type(string text)
    {
        foreach (var c in text)
        {
            if (c == ' ') { Press(0x39); continue; }
            var at = "\0\x001b1234567890-=\0\tqwertyuiop[]\n\0asdfghjkl;'`\0\\zxcvbnm,./".IndexOf(char.ToLowerInvariant(c));
            var up = "!@#$%^&*()_+".IndexOf(c) is >= 0 and var u ? u + 2 : c switch { '"' => 0x28, ':' => 0x27, '~' => 0x29, '|' => 0x2B, '<' => 0x33, '>' => 0x34, '?' => 0x35, '{' => 0x1A, '}' => 0x1B, _ => 0 };
            if (up > 0 || char.IsUpper(c)) { Screen.Key(0x2A, true); Press(up > 0 ? up : at); Screen.Key(0x2A, false); } else if (at > 0) Press(at);
        }
    }

    /// <summary>Окно потеряло внимание: отпускания клавиш оно уже не увидит.</summary>
    public void ReleaseKeys() { foreach (var k in _held) Screen.Key(k, false); _held.Clear(); }

    /// <summary>Гость сохраняет диск и выключается сам. false: не успел.</summary>
    public bool Stop(double seconds = 12)
    {
        (_stopping, Ready) = (true, false);
        var clean = true;
        if (_bridge is { HasExited: false } p)
        {
            try { p.StandardInput.Close(); } catch (IOException) { }
            if (!(clean = p.WaitForExit(TimeSpan.FromSeconds(seconds)))) p.Kill();
        }
        Dispose();
        return clean;
    }

    public int ExitCode => _bridge is { HasExited: true } p ? p.ExitCode : -1;
    public void Dispose() { _stopping = true; Screen.Dispose(); Channel.Dispose(); }
}
