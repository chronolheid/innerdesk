namespace InnerDesk.Translator;

public enum StageMode { Background, Window }

/// <summary>Место на экране гостя, в точках.</summary>
public readonly record struct Area(int X, int Y, int W, int H);

/// <summary>
/// Транслятор, половина хозяина: ваша программа остаётся на своей видеокарте, но на столе гостя выглядит его программой.
/// Говорит, куда рисовать картинку (Mode, Place), и решает, кому достаётся мышь и клавиатура: вам или гостю.
/// </summary>
public sealed class Stage
{
    /// <summary>Цвет-ключ, RGB. Тот же стоит в translator/guest/python/stage.py.</summary>
    public const uint Key = 0x010002;

    private readonly Guest _guest;
    private int _x = -1, _y = -1, _buttons = -1;
    private bool _held, _heldByHost;

    public StageMode Mode { get; private set; }
    /// <summary>Где окно с вашей картинкой. В режиме Background пусто: вам отдан весь экран.</summary>
    public Area? Place { get; private set; }
    /// <summary>Место вашей программы в фокусе: клавиши её.</summary>
    public bool Focus { get; private set; } = true;
    /// <summary>Мышь над вашей картинкой, а не над окном гостя.</summary>
    public bool Over { get; private set; } = true;

    public Stage(Guest guest)
    {
        _guest = guest;
        guest.Use(q =>
        {
            switch (q.Op)
            {
                case "stage.focus": Focus = q.Bool(0); break;
                case "stage.place":
                    // Числа пришли от гостя: рисовать за пределами экрана или в окно без размера нельзя.
                    var a = new Area((int)Math.Clamp(q.Int(1), -16384, 16384), (int)Math.Clamp(q.Int(2), -16384, 16384), (int)Math.Clamp(q.Int(3), 0, 16384), (int)Math.Clamp(q.Int(4), 0, 16384));
                    if (q.Text(0) == "window" && a is { W: > 0, H: > 0 }) (Mode, Place) = (StageMode.Window, a); else if (q.Text(0) == "background") (Mode, Place) = (StageMode.Background, null);
                    break;
                default: return false;
            }
            guest.Answer(q.Id, null);
            return true;
        });
    }

    /// <summary>Попросить гостя показать вас фоном или в окне. Место придёт само.</summary>
    public void Show(StageMode mode) => _guest.Tell("stage", new { mode = mode == StageMode.Window ? "window" : "background" });

    /// <summary>
    /// Каждый кадр, до своей обработки мыши. Отдаёт мышь гостю и говорит, ваша ли она: вернулось false, значит указатель над его окном.
    /// buttons: 1 левая, 2 средняя, 4 правая. clear: прозрачна ли точка экрана гостя.
    /// </summary>
    public bool Mouse(int x, int y, int buttons, float wheel, Func<int, int, bool> clear)
    {
        var (w, h) = _guest.Screen.Now;
        var inside = x >= 0 && y >= 0 && x < w && y < h;
        var hole = inside && clear(x, y);
        // Кто поймал нажатие, тот держит мышь до отпускания.
        if (buttons != 0 && !_held) _heldByHost = hole;
        _held = buttons != 0;
        Over = _held ? _heldByHost : hole;
        if (!inside && !_held) return Over;
        if ((x, y, buttons) != (_x, _y, _buttons)) { (_x, _y, _buttons) = (x, y, buttons); _guest.Screen.Mouse(x, y, buttons); }
        if (wheel != 0 && !Over)
            for (var i = Math.Clamp((int)MathF.Ceiling(MathF.Abs(wheel)), 1, 8); i > 0; i--) { _guest.Screen.Mouse(x, y, buttons | (wheel > 0 ? 8 : 16)); _guest.Screen.Mouse(x, y, buttons); }
        return Over;
    }
}
