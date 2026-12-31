using System.Collections.Concurrent;
using System.Net.Sockets;
using System.Text.Json;

namespace InnerDesk;

/// <summary>Вопрос из машины. Мост уже проверил имя, виды и длину значений, но отвечает хозяин всё равно только тем, что пользователю можно видеть.</summary>
public sealed record Question(long Id, string Op, JsonElement[] Args)
{
    public string Text(int i) => i < Args.Length && Args[i].ValueKind == JsonValueKind.String ? Args[i].GetString()! : "";
    public long Int(int i) => i < Args.Length && Args[i].ValueKind == JsonValueKind.Number && Args[i].TryGetInt64(out var n) ? n : 0;
    public bool Bool(int i) => i < Args.Length && Args[i].ValueKind == JsonValueKind.True;
}

/// <summary>Строки JSON между хозяином и мостом.</summary>
public sealed class Channel(string path) : IDisposable
{
    private readonly ConcurrentQueue<Question> _in = [];
    private readonly BlockingCollection<byte[]> _out = new(4096);
    private Socket? _socket;
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);

    public bool TryRead(out Question q) => _in.TryDequeue(out q!);

    public void Run()
    {
        _socket = new Socket(AddressFamily.Unix, SocketType.Stream, ProtocolType.Unspecified);
        _socket.Connect(new UnixDomainSocketEndPoint(path));
        using var stream = new NetworkStream(_socket, false);
        new Thread(() =>
        {
            try { foreach (var b in _out.GetConsumingEnumerable()) stream.Write(b); }
            catch (Exception e) when (e is IOException or ObjectDisposedException) { }
        }) { IsBackground = true, Name = "machine.out" }.Start();
        using var r = new StreamReader(stream);
        while (r.ReadLine() is { } line)
        {
            using var d = JsonDocument.Parse(line);
            var e = d.RootElement;
            _in.Enqueue(new(e.GetProperty("id").GetInt64(), e.GetProperty("op").GetString()!, [.. e.GetProperty("args").EnumerateArray().Select(a => a.Clone())]));
        }
    }

    // Очередь полна: мост не читает. Ждать его кадром нельзя, строка пропадёт.
    private void Put(object o) { if (!_out.IsAddingCompleted) _out.TryAdd([.. JsonSerializer.SerializeToUtf8Bytes(o, Json), (byte)'\n']); }
    public void Answer(long id, object? ok) => Put(new Dictionary<string, object?> { ["id"] = id, ["ok"] = ok });
    public void Refuse(long id, string why) => Put(new Dictionary<string, object?> { ["id"] = id, ["error"] = why });
    public void Tell(string name, object? data) => Put(new Dictionary<string, object?> { ["event"] = name, ["data"] = data });
    public void Dispose() { _out.CompleteAdding(); _socket?.Dispose(); }
}
