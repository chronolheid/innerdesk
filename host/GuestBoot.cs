
namespace InnerDesk;

/// <param name="Mood">good, warm, bad или пусто: цвет значения.</param>
public sealed record BootPart(string Label, string Text, string Mood = "");
/// <param name="Text">Что сказать человеку.</param>
/// <param name="Ask">Подпись строки ввода. Пусто: только ждём.</param>
/// <param name="Why">Почему прошлый ответ не подошёл.</param>
public sealed record LoginForm(string Text, string Ask = "", string Why = "");

/// <summary>
/// Экран загрузки гостя показывает, что загружает программа, и спрашивает имя. Стол открывается только после Enter.
/// Ничего не загружаете: вызовите Enter сразу.
/// </summary>
public sealed class GuestBoot
{
    private readonly Guest _guest;
    private readonly List<string[]> _lines = [];
    private object[] _icons = [];
    private BootPart[][] _head = [];
    private string _job = "", _hint = "";
    private LoginForm? _login;

    /// <summary>Экран загрузки уже виден: свой можно не рисовать.</summary>
    public bool Shown { get; private set; }
    public bool Entered { get; private set; }
    /// <summary>Экран загрузки ушёл: стол открыт и нарисован.</summary>
    public bool Gone { get; private set; }
    /// <summary>Журнал ядра гостя. Нужен, если загрузку вы показываете сами.</summary>
    public Action<string[]>? Kernel { get; set; }
    /// <summary>Человек ввёл ответ на LoginForm.Ask.</summary>
    public Action<string>? Answered { get; set; }

    public GuestBoot(Guest guest)
    {
        _guest = guest;
        guest.Use(q =>
        {
            switch (q.Op)
            {
                case "boot.look": guest.Answer(q.Id, new { icons = _icons, lines = _lines, head = _head, job = _job, hint = _hint, login = _login, enter = Entered }); return true;
                case "boot.shown": Shown = true; guest.Answer(q.Id, null); return true;
                case "boot.gone": Gone = Entered; guest.Answer(q.Id, null); return true;
                case "boot.kernel": Kernel?.Invoke(q.Text(0).Split('\n')); guest.Answer(q.Id, null); return true;
                case "boot.login": if (_login is { Ask: not "" }) Answered?.Invoke(q.Text(0)); guest.Answer(q.Id, null); return true;
                default: return false;
            }
        });
    }

    /// <summary>Картинки PNG в верхнем ряду. Назвать до запуска гостя.</summary>
    public void Icons(IEnumerable<(byte[] Png, int W, int H)> all) => _icons = [.. all.Select(i => new { data = Convert.ToBase64String(i.Png), w = i.W, h = i.H })];

    /// <param name="fresh">Новые строки: отметка ok, warn, fail или пусто и текст.</param>
    /// <param name="job">Чего ждём прямо сейчас.</param>
    /// <param name="hint">Просьба к человеку внизу экрана.</param>
    public void Put(IEnumerable<(string Mark, string Text)> fresh, BootPart[][] head, string job, string hint)
    {
        string[][] add = [.. fresh.Select(x => new[] { x.Mark, x.Text })];
        _lines.AddRange(add);
        if (_lines.Count > 400) _lines.RemoveRange(0, _lines.Count - 400);
        var changed = !Same(head, _head);
        if (add.Length == 0 && !changed && job == _job && hint == _hint) return;
        (_head, _job, _hint) = (head, job, hint);
        if (!Entered) _guest.Tell("boot", new { lines = add, head = changed ? head : null, job, hint });
    }

    private static bool Same(BootPart[][] a, BootPart[][] b) => a.Length == b.Length && a.Zip(b).All(x => x.First.AsSpan().SequenceEqual(x.Second));

    /// <summary>null: спрашивать нечего.</summary>
    public void Login(LoginForm? form)
    {
        if (form == _login || Entered) return;
        _login = form;
        _guest.Tell("boot", new { login = form });
    }

    /// <summary>Загрузка закончена, человек известен: открыть стол.</summary>
    public void Enter()
    {
        if (Entered) return;
        (Entered, _login) = (true, null);
        _guest.Tell("boot", new { enter = true });
    }
}
