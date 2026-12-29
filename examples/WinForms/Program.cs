using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using InnerDesk;
using InnerDesk.Translator;

// Обычная программа Windows, которая стала программой в Linux: шары рисует она сама, а стол LXDE лежит поверх.
//   innerdesk-winforms папка [--window] [--shot файл секунды]
// папка: bzImage, rootfs.squashfs, apps.tar, мост и qemu. --window: показать себя окном, а не фоном.
// Внутри гостя, в терминале: python3 -c "import innerdesk; innerdesk.call('app.color', 200)"
ApplicationConfiguration.Initialize();
if (args.Length == 0 || GuestFiles.Find([args[0]], out var missing) is not { } files) { MessageBox.Show("Первым ключом назовите папку с образом гостя"); return 2; }
Application.Run(new Demo(files, args));
return 0;

sealed class Demo : Form
{
    private readonly Guest _guest;
    private readonly Stage _stage;
    private readonly GuestBoot _boot;
    private readonly System.Windows.Forms.Timer _timer = new() { Interval = 16 };
    private readonly System.Diagnostics.Stopwatch _clock = System.Diagnostics.Stopwatch.StartNew();
    private readonly string? _shot;
    private readonly double _shotAt;
    private Picture? _picture;
    private Bitmap? _screen;
    private int _hue = 210;
    private bool _windowed;

    public Demo(GuestFiles files, string[] args)
    {
        (Text, ClientSize, DoubleBuffered, KeyPreview) = ("InnerDesk: a Windows app inside Linux", new Size(1280, 720), true, true);
        var home = Path.Combine(Path.GetTempPath(), "innerdesk-winforms");
        _guest = new Guest(new(files, Path.Combine(AppContext.BaseDirectory, "rules.json"), Path.Combine(home, "disk.qcow2"), Path.Combine(home, "run"), Path.Combine(home, "bridge.log")), Stage.Key);
        (_boot, _stage) = (new GuestBoot(_guest), new Stage(_guest));
        _guest.Screen.Resized += (w, h) => _picture = new Picture(w, h);
        _guest.Screen.Surface = () => _picture;
        _guest.Asked = q =>
        {
            if (q.Op == "app.hello") _guest.Answer(q.Id, $"Hello, {q.Text(0)}");
            else if (q.Op == "app.color") { _hue = (int)(((q.Int(0) % 360) + 360) % 360); _guest.Answer(q.Id, null); }
            else _guest.Refuse(q.Id, "no such call");
        };
        _boot.Enter();
        _guest.Start();
        _windowed = args.Contains("--window");
        if (Array.IndexOf(args, "--shot") is >= 0 and var i) (_shot, _shotAt) = (args[i + 1], double.Parse(args[i + 2], System.Globalization.CultureInfo.InvariantCulture));
        _timer.Tick += (_, _) => Step();
        _timer.Start();
        FormClosed += (_, _) => { _timer.Stop(); _guest.Stop(); };
        Deactivate += (_, _) => _guest.ReleaseKeys();
    }

    private void Step()
    {
        _guest.Update(ClientSize.Width, ClientSize.Height);
        if (_guest.Failed) { _timer.Stop(); MessageBox.Show(_guest.Why); Close(); return; }
        if (_windowed && _clock.Elapsed.TotalSeconds > 9) { _windowed = false; _stage.Show(StageMode.Window); }
        var p = PointToClient(MousePosition);
        var b = MouseButtons;
        if (_picture is { } s && ContainsFocus) _stage.Mouse(p.X, p.Y, (b.HasFlag(MouseButtons.Left) ? 1 : 0) | (b.HasFlag(MouseButtons.Middle) ? 2 : 0) | (b.HasFlag(MouseButtons.Right) ? 4 : 0), 0, s.Clear);
        Invalidate();
        if (_shot is not null && _clock.Elapsed.TotalSeconds > _shotAt) { using var all = new Bitmap(ClientSize.Width, ClientSize.Height); DrawToBitmap(all, ClientRectangle); all.Save(_shot, ImageFormat.Png); Close(); }
    }

    protected override void WndProc(ref Message m)
    {
        // Номер клавиши гостю нужен настоящий, а не буква: раскладка у него своя.
        if (m.Msg is 0x100 or 0x101 or 0x104 or 0x105) { var l = m.LParam.ToInt64(); _guest.Key((int)(l >> 16 & 0xFF) | ((l >> 24 & 1) != 0 ? 0x100 : 0), m.Msg is 0x100 or 0x104); return; }
        base.WndProc(ref m);
    }

    protected override void OnPaint(PaintEventArgs e)
    {
        var g = e.Graphics;
        // Своя картинка: на весь экран или в окно, которое показывает гость.
        var at = _stage.Place is { } a ? new Rectangle(a.X, a.Y, a.W, a.H) : ClientRectangle;
        g.SetClip(at);
        Scene(g, at);
        g.ResetClip();
        if (_picture is not { } s || !_guest.Ready) return;
        if (_screen?.Size != new Size(s.W, s.H)) { _screen?.Dispose(); _screen = new Bitmap(s.W, s.H, PixelFormat.Format32bppArgb); }
        var bits = _screen.LockBits(new(0, 0, s.W, s.H), ImageLockMode.WriteOnly, PixelFormat.Format32bppArgb);
        lock (s.Gate)
        {
            var row = new int[s.W];
            for (var y = 0; y < s.H; y++)
            {
                var from = System.Runtime.InteropServices.MemoryMarshal.Cast<uint, int>(s.Pixels.Slice(y * s.Stride, s.W));
                from.CopyTo(row);
                System.Runtime.InteropServices.Marshal.Copy(row, 0, bits.Scan0 + y * bits.Stride, s.W);
            }
        }
        _screen.UnlockBits(bits);
        g.DrawImageUnscaled(_screen, 0, 0);
    }

    private void Scene(Graphics g, Rectangle at)
    {
        var t = _clock.Elapsed.TotalSeconds;
        using (var back = new LinearGradientBrush(new Rectangle(at.X, at.Y, Math.Max(1, at.Width), Math.Max(1, at.Height)), Tone(_hue, .25), Tone(_hue + 60, .08), 60)) g.FillRectangle(back, at);
        g.SmoothingMode = SmoothingMode.AntiAlias;
        for (var i = 0; i < 24; i++)
        {
            var r = at.Height * (.04 + .06 * (i % 5) / 5);
            double x = at.X + at.Width * (.5 + .45 * Math.Sin(t * (.2 + i * .017) + i * 1.7)), y = at.Y + at.Height * (.5 + .42 * Math.Cos(t * (.3 + i * .013) + i * 2.3));
            using var ball = new SolidBrush(Color.FromArgb(150, Tone(_hue + i * 9, .8)));
            g.FillEllipse(ball, (float)(x - r), (float)(y - r), (float)(2 * r), (float)(2 * r));
        }
    }

    private static Color Tone(double hue, double light)
    {
        double C(double shift) => Math.Clamp(Math.Abs((hue / 60 + shift) % 6 - 3) - 1, 0, 1) * light + light * .15;
        return Color.FromArgb((int)(255 * Math.Min(1, C(0))), (int)(255 * Math.Min(1, C(4))), (int)(255 * Math.Min(1, C(2))));
    }
}
