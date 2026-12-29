//! Запуск QEMU: ничего лишнего, без сети, без USB, без общих папок. Умирает вместе с мостом.

use serde_json::Value;
use socket2::Socket;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

pub struct Machine { child: Child, #[cfg(windows)] _job: job::Job }

/// Ускоритель этой системы. Без него машина в десятки раз медленнее.
const ACCEL: &str = if cfg!(windows) { "whpx" } else if cfg!(target_os = "macos") { "hvf" } else { "kvm" };

impl Machine {
    pub fn start(config: &Value, qemu: &str, image: &str, data: &str, run: &Path) -> Result<Machine, Box<dyn std::error::Error>> {
        let tool = |n: &str| Path::new(qemu).join(if cfg!(windows) { format!("{n}.exe") } else { n.into() });
        let file = |n: &str| Path::new(image).join(n);
        for f in ["bzImage", "rootfs.squashfs", "apps.tar"] { if !file(f).exists() { return Err(format!("нет образа {}", file(f).display()).into()); } }
        if !Path::new(data).exists() {
            let made = quiet(Command::new(tool("qemu-img")).args(["create", "-q", "-f", "qcow2", data, "8G"])).status()?;
            if !made.success() { return Err("диск игрока не создан".into()); }
        }
        let num = |k: &str, or: u64, least: u64, most: u64| config.get(k).and_then(Value::as_u64).unwrap_or(or).clamp(least, most);
        let cpu = config.get("cpu").and_then(Value::as_str).unwrap_or("max");
        // Запятая разделяет ключи QEMU: в пути она удваивается.
        let p = |x: &Path| x.display().to_string().replace(',', ",,");
        let sock = |n: &str| p(&run.join(n));
        let append = format!("root=/dev/vda ro rootfstype=squashfs quiet loglevel=3 console=ttyS0 panic=-1 innerdesk.zone={}", std::env::var("INNERDESK_ZONE").unwrap_or_else(|_| "0".into()).parse::<i32>().unwrap_or(0));
        // Проверка изнутри: имя одного из файлов /opt/innerdesk/python. Просит хозяин, гостю это недоступно.
        let check = std::env::var("INNERDESK_RUN").ok().filter(|n| !n.is_empty() && n.chars().all(|c| c.is_ascii_lowercase() || c == '_'));
        let append = check.map_or(append.clone(), |n| format!("{append} innerdesk.run={n}"));
        let mut c = Command::new(tool("qemu-system-x86_64"));
        c.args(["-nodefaults", "-no-user-config", "-no-reboot", "-machine", "q35,hpet=off,vmport=off", "-accel", ACCEL, "-cpu", cpu, "-rtc", "base=utc", "-nic", "none", "-display", "none", "-monitor", "none"]);
        c.args(["-m", &num("memory", 1024, 384, 8192).to_string(), "-smp", &num("cores", 3, 1, 8).to_string()]);
        c.arg("-kernel").arg(file("bzImage")).args(["-append", &append]);
        for (id, path, format, ro) in [("root", file("rootfs.squashfs"), "raw", "on"), ("apps", file("apps.tar"), "raw", "on"), ("data", data.into(), "qcow2", "off")] {
            c.arg("-drive").arg(format!("if=none,id={id},file={},format={format},readonly={ro}", p(&path)));
            c.arg("-device").arg(format!("virtio-blk-pci,drive={id},disable-legacy=on"));
        }
        for d in ["virtio-gpu-pci,max_outputs=1,xres=1280,yres=720", "virtio-keyboard-pci", "virtio-tablet-pci", "virtio-rng-pci", "virtio-serial-pci,max_ports=2"] { c.args(["-device", d]); }
        c.arg("-chardev").arg(format!("socket,id=game,path={},server=on,wait=off", sock("guest.sock"))).args(["-device", "virtserialport,chardev=game,name=innerdesk.host"]);
        c.arg("-chardev").arg(format!("socket,id=qmp,path={},server=on,wait=off", sock("qmp.sock"))).args(["-mon", "chardev=qmp,mode=control"]);
        c.arg("-chardev").arg(format!("socket,id=log,path={},server=on,wait=off", sock("serial.sock"))).args(["-serial", "chardev:log"]);
        c.arg("-vnc").arg(format!("unix:{},power-control=off,share=force-shared", sock("screen.sock")));
        let child = quiet(&mut c).stdin(Stdio::null()).spawn().map_err(|e| format!("QEMU не запустился: {e}"))?;
        #[cfg(windows)]
        let job = job::Job::hold(&child)?;
        Ok(Machine { child, #[cfg(windows)] _job: job })
    }

    /// Закрылась ли машина.
    pub fn over(&mut self) -> Option<String> { self.child.try_wait().ok().flatten().map(|s| s.to_string()) }
}

impl Drop for Machine { fn drop(&mut self) { let _ = self.child.kill(); } }

fn quiet(c: &mut Command) -> &mut Command {
    #[cfg(windows)]
    { use std::os::windows::process::CommandExt; c.creation_flags(0x0800_0000); }
    c
}

/// Ждёт, пока QEMU откроет сокет. Он открывает их по очереди, а файл сокета появляется раньше, чем его начинают слушать:
/// на занятом компьютере между первым и последним проходит заметное время. Поэтому так подключаются ко всем, а не только к первому.
pub fn wait(path: &Path, mut over: impl FnMut() -> Option<String>) -> Result<Socket, Box<dyn std::error::Error>> {
    let from = Instant::now();
    loop {
        let why = match crate::connect(path) { Ok(s) => return Ok(s), Err(e) => e };
        if let Some(code) = over() { return Err(format!("QEMU не запустился: {code}").into()); }
        if from.elapsed() > Duration::from_secs(60) { return Err(format!("QEMU молчит, {}: {why}", path.file_name().unwrap_or_default().display()).into()); }
        std::thread::sleep(Duration::from_millis(30));
    }
}

/// QEMU сидит в задании Windows: не переживёт мост, не запустит других программ, не тронет чужие окна и буфер обмена.
#[cfg(windows)]
mod job {
    use std::os::windows::io::AsRawHandle;
    use windows_sys::Win32::Foundation::{CloseHandle, HANDLE};
    use windows_sys::Win32::System::JobObjects::*;

    pub struct Job(HANDLE);
    unsafe impl Send for Job {}

    impl Job {
        pub fn hold(child: &std::process::Child) -> std::io::Result<Job> {
            unsafe {
                let job = Job(CreateJobObjectW(std::ptr::null(), std::ptr::null()));
                let mut most: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = std::mem::zeroed();
                most.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_ACTIVE_PROCESS | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION;
                most.BasicLimitInformation.ActiveProcessLimit = 1;
                let ui = JOBOBJECT_BASIC_UI_RESTRICTIONS { UIRestrictionsClass: JOB_OBJECT_UILIMIT_READCLIPBOARD | JOB_OBJECT_UILIMIT_WRITECLIPBOARD | JOB_OBJECT_UILIMIT_HANDLES | JOB_OBJECT_UILIMIT_GLOBALATOMS | JOB_OBJECT_UILIMIT_DESKTOP | JOB_OBJECT_UILIMIT_EXITWINDOWS | JOB_OBJECT_UILIMIT_SYSTEMPARAMETERS | JOB_OBJECT_UILIMIT_DISPLAYSETTINGS };
                let ok = SetInformationJobObject(job.0, JobObjectExtendedLimitInformation, &most as *const _ as _, size_of_val(&most) as u32) != 0
                    && SetInformationJobObject(job.0, JobObjectBasicUIRestrictions, &ui as *const _ as _, size_of_val(&ui) as u32) != 0
                    && AssignProcessToJobObject(job.0, child.as_raw_handle() as HANDLE) != 0;
                if ok { Ok(job) } else { Err(std::io::Error::last_os_error()) }
            }
        }
    }
    impl Drop for Job { fn drop(&mut self) { unsafe { CloseHandle(self.0); } } }
}
