using InnerDesk;
using InnerDesk.Translator;

// Гость без окна и без вашей программы: загрузить, пройти вход, понажимать, снять экран, выключить.
//   innerdesk-probe --image папка --rules rules.json [--data папка] [--size 1280x720] [--login] [--run check] [--do "wait 5; shot a.png"]
// --login: спросить имя на экране загрузки. --run check: проверка запоров изнутри, её вывод в журнале.
// Код выхода 0: гость поздоровался и выключился сам.
Console.OutputEncoding = System.Text.Encoding.UTF8;
string? Arg(string n) => Array.IndexOf(args, n) is >= 0 and var i && i + 1 < args.Length ? args[i + 1] : null;
if (Arg("--rules") is not { } rules || GuestFiles.Find([Arg("--image") ?? "out"], out var missing) is not { } files) { Console.Error.WriteLine("нужны --rules файл и --image папка с bzImage, rootfs.squashfs, apps.tar, мостом и qemu"); return 2; }
var data = Arg("--data") ?? Path.Combine(Path.GetTempPath(), "innerdesk-probe");
var size = (Arg("--size") ?? "1280x720").Split('x').Select(int.Parse).ToArray();
using var guest = new Guest(new(files, rules, Path.Combine(data, "disk.qcow2"), Path.Combine(data, "run"), Path.Combine(data, "bridge.log"), Arg("--run") ?? ""), Stage.Key);
var boot = new GuestBoot(guest);
var stage = new Stage(guest);
guest.Asked = q => { if (q.Op == "app.hello") guest.Answer(q.Id, "Привет, " + q.Text(0)); else guest.Refuse(q.Id, "этого проба не умеет"); };
var run = new Headless(guest, size[0], size[1]) { Own = (word, rest) =>
{
    switch (word)
    {
        case "window": stage.Show(StageMode.Window); return true;
        case "background": stage.Show(StageMode.Background); return true;
        case "place": Console.WriteLine($"место: {stage.Mode} {stage.Place}, фокус {stage.Focus}"); return true;
        default: return false;
    }
} };
boot.Put([("ok", "Probe: line one"), ("warn", "Probe: line two"), ("", "Probe: line three")], [[new("Welcome to", "InnerDesk")]], "Probe is waiting", "");
boot.Answered = name => { Console.WriteLine($"{run.Seconds:0.0} с: вошёл {name}"); boot.Enter(); };
if (args.Contains("--login")) boot.Login(new("What is your name?", "login")); else boot.Enter();
if (!run.Start()) { Console.WriteLine("гость не поздоровался: " + guest.Why); guest.Stop(); return 1; }
Console.WriteLine($"{run.Seconds:0.0} с: служба на связи");
run.Do(Arg("--do") ?? "wait 5");
var (early, from) = (guest.Failed, run.Seconds);
var clean = guest.Stop();
Console.WriteLine($"выключение: {run.Seconds - from:0.0} с, код {guest.ExitCode}");
Console.WriteLine("--- linux.log ---\n" + File.ReadAllText(Path.Combine(data, "run", "linux.log")));
return early || !clean ? 1 : guest.ExitCode;
