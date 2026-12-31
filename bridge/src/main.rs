//! Мост между программой и Linux внутри неё.
//!
//! Он запускает QEMU без сетевой карты и передаёт строки между двумя каналами: virtio-serial гостя и сокетом хозяина.
//! Сам мост в сеть не ходит, файлов по просьбе гостя не читает и команд не выполняет: таких вызовов в нём нет.
//!
//! Ключи: --rules файл --qemu папка --image папка --data файл --run папка.
//! Закрылся ввод (хозяин вышел или упал): машина сохраняет диск и выключается.

mod machine;
mod rules;

use rules::{MAX_LINE, MAX_WAITING, Rules};
use serde_json::{Value, json};
use socket2::{Domain, SockAddr, Socket, Type};
use std::collections::HashSet;
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::mpsc::{Receiver, Sender, channel};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

/// Сколько байт может лежать в очереди к тому, кто не читает.
const MAX_QUEUE: usize = 16 * 1024 * 1024;
/// Самая длинная строка от хозяина: весь справочник помещается.
const MAX_REPLY: usize = 8 * 1024 * 1024;

/// Сколько журнала Linux остаётся на диске.
const MAX_LOG: usize = 1024 * 1024;

pub fn say(text: &str) { println!("{text}"); }

pub fn connect(path: &Path) -> std::io::Result<Socket> {
    let s = Socket::new(Domain::UNIX, Type::STREAM, None)?;
    s.connect(&SockAddr::unix(path)?)?;
    Ok(s)
}

/// Очередь на запись: пишет свой поток, поэтому молчащий получатель никого не держит.
#[derive(Clone)]
struct Out { to: Sender<Vec<u8>>, size: Arc<AtomicUsize> }

impl Out {
    fn new() -> (Out, Receiver<Vec<u8>>) {
        let (to, from) = channel();
        (Out { to, size: Arc::new(AtomicUsize::new(0)) }, from)
    }
    /// false: получатель не читает, строка выброшена.
    fn line(&self, v: &Value) -> bool {
        let mut b = v.to_string().into_bytes();
        b.push(b'\n');
        if self.size.fetch_add(b.len(), Ordering::Relaxed) + b.len() > MAX_QUEUE {
            self.size.fetch_sub(b.len(), Ordering::Relaxed);
            return false;
        }
        self.to.send(b).is_ok()
    }
    fn pump(&self, from: Receiver<Vec<u8>>, to: impl Fn(&[u8]) -> bool + Send + 'static) {
        let size = self.size.clone();
        std::thread::spawn(move || for b in from { size.fetch_sub(b.len(), Ordering::Relaxed); if !to(&b) { return; } });
    }
}

/// Читает строки не длиннее max. Слишком длинная пропускается целиком и приходит пустой.
fn lines(from: impl Read, max: usize, mut each: impl FnMut(&[u8])) {
    let mut r = BufReader::with_capacity(64 * 1024, from);
    let (mut line, mut skip) = (Vec::new(), false);
    loop {
        let part = match r.fill_buf() { Ok(p) if !p.is_empty() => p, _ => return };
        let end = part.iter().position(|b| *b == b'\n');
        let n = end.unwrap_or(part.len());
        if line.len() + n > max { skip = true; line.clear(); }
        if !skip { line.extend_from_slice(&part[..n]); }
        r.consume(n + end.is_some() as usize);
        if end.is_some() { each(&line); line.clear(); skip = false; }
    }
}

/// Журнал Linux на диск хозяина, но не больше предела: гость не должен заполнить диск Windows. Лишнее читаем и выбрасываем.
fn keep(mut from: impl Read, mut to: impl Write, mut left: usize) {
    let mut b = [0u8; 4096];
    while let Ok(n) = from.read(&mut b) {
        if n == 0 { return; }
        let _ = to.write_all(&b[..n.min(left)]);
        left -= n.min(left);
    }
}

fn arg(name: &str) -> Option<String> {
    let all: Vec<String> = std::env::args().collect();
    all.iter().position(|a| a == name).and_then(|i| all.get(i + 1).cloned())
}

fn main() {
    if let Err(e) = run() { eprintln!("ошибка: {e}"); std::process::exit(1); }
}

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let need = |n: &str| arg(n).ok_or(format!("нужен ключ {n}"));
    let config: Value = serde_json::from_slice(&std::fs::read(need("--rules")?)?)?;
    let rules = Arc::new(Mutex::new(Rules::whole(&config)?));
    let run = PathBuf::from(need("--run")?);
    std::fs::create_dir_all(&run)?;
    let path = |n: &str| run.join(n);
    for n in ["host.sock", "guest.sock", "screen.sock", "qmp.sock", "serial.sock"] { let _ = std::fs::remove_file(path(n)); }

    let door = Socket::new(Domain::UNIX, Type::STREAM, None)?;
    door.bind(&SockAddr::unix(path("host.sock"))?)?;
    door.listen(1)?;

    let mut vm = machine::Machine::start(&config, &need("--qemu")?, &need("--image")?, &need("--data")?, &run)?;
    let guest = machine::wait(&path("guest.sock"), || vm.over())?;
    let qmp = machine::wait(&path("qmp.sock"), || vm.over())?;
    let serial = machine::wait(&path("serial.sock"), || vm.over())?;
    let log = std::fs::File::create(path("linux.log"))?;
    std::thread::spawn(move || keep(&serial, log, MAX_LOG));
    say("машина запущена");

    let waiting: Arc<Mutex<HashSet<u64>>> = Arc::default();
    let (to_guest, q) = Out::new();
    let g = guest.try_clone()?;
    to_guest.pump(q, move |b| (&g).write_all(b).is_ok());
    let (to_host, q) = Out::new();
    let host: Arc<Mutex<Option<Socket>>> = Arc::default();
    let now = host.clone();
    to_host.pump(q, move |b| { if let Some(s) = now.lock().unwrap().as_ref() { let _ = (&*s).write_all(b); } true });

    // Гость спрашивает.
    let (rules2, waiting2, back) = (rules.clone(), waiting.clone(), to_guest.clone());
    std::thread::spawn(move || {
        let (mut told, mut second) = (0, Instant::now());
        lines(&guest, MAX_LINE, |line| {
            if line.is_empty() { return; }
            let refused = match rules2.lock().unwrap().question(line, Instant::now()) {
                Ok(q) => {
                    let mut w = waiting2.lock().unwrap();
                    // Служба в госте перезапустилась: прежних вопросов больше никто не ждёт.
                    if q.op == "hello" { w.clear(); }
                    if w.len() >= MAX_WAITING { rules::Refusal { id: Some(q.id), why: "слишком много вопросов сразу".into() } }
                    else if !w.insert(q.id) { rules::Refusal { id: None, why: "номер уже занят".into() } }
                    else { to_host.line(&json!({"id": q.id, "op": q.op, "args": q.args})); return; }
                }
                Err(no) => no,
            };
            if second.elapsed() > Duration::from_secs(1) { (told, second) = (0, Instant::now()); }
            told += 1;
            if told <= 5 { say(&format!("отклонено: {}", refused.why)); }
            if let Some(id) = refused.id { back.line(&json!({"id": id, "error": refused.why})); }
        });
    });

    // Игра отвечает и рассказывает. Отвечать можно только на заданный вопрос.
    let to_guest2 = to_guest.clone();
    std::thread::spawn(move || loop {
        let Ok((s, _)) = door.accept() else { return };
        say("хозяин подключился");
        *host.lock().unwrap() = s.try_clone().ok();
        lines(&s, MAX_REPLY, |line| {
            let Ok(v) = serde_json::from_slice::<Value>(line) else { return };
            if let Some(id) = v.get("id").and_then(Value::as_u64) {
                if !waiting.lock().unwrap().remove(&id) { return; }
                let reply = match v.get("error") { Some(e) => json!({"id": id, "error": e}), None => json!({"id": id, "ok": v.get("ok").unwrap_or(&Value::Null)}) };
                if !to_guest.line(&reply) { say("гость не читает ответы"); }
            } else if let Some(name) = v.get("event").and_then(Value::as_str) && rules.lock().unwrap().event(name) {
                to_guest.line(&json!({"event": name, "data": v.get("data").unwrap_or(&Value::Null)}));
            }
        });
        *host.lock().unwrap() = None;
        waiting.lock().unwrap().clear();
    });

    // Ввод закрыт: хозяина больше нет.
    let (gone, end) = channel::<()>();
    std::thread::spawn(move || { let _ = std::io::copy(&mut std::io::stdin(), &mut std::io::sink()); let _ = gone.send(()); });
    loop {
        if end.recv_timeout(Duration::from_millis(200)).is_ok() { break; }
        if let Some(code) = vm.over() { return Err(format!("QEMU закрылся: {code}").into()); }
    }
    say("выключаюсь");
    to_guest2.line(&json!({"event": "halt", "data": null}));
    let from = Instant::now();
    while from.elapsed() < Duration::from_secs(6) {
        if vm.over().is_some() { say("диск сохранён"); return Ok(()); }
        std::thread::sleep(Duration::from_millis(50));
    }
    let _ = (&qmp).write_all(b"{\"execute\":\"qmp_capabilities\"}\n{\"execute\":\"quit\"}\n");
    std::thread::sleep(Duration::from_secs(2));
    say("машина не ответила, остановлена");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn long_lines_are_dropped_whole() {
        let mut got = vec![];
        lines(&b"one\n0123456789012\ntwo\nrest"[..], 10, |l| got.push(String::from_utf8(l.to_vec()).unwrap()));
        assert_eq!(got, ["one", "", "two"]);
    }

    #[test]
    fn log_has_a_limit() {
        let mut got = vec![];
        keep(&vec![7u8; 50_000][..], &mut got, 10_000);
        assert_eq!(got.len(), 10_000);
    }

    /// Сокет уже есть, но его ещё не слушают: Windows отвечает отказом 10061. Это не поломка, надо подождать.
    #[test]
    fn slow_socket_is_waited_for() {
        let file = std::env::temp_dir().join(format!("innerdesk-{}.sock", std::process::id()));
        let _ = std::fs::remove_file(&file);
        let late = Socket::new(Domain::UNIX, Type::STREAM, None).unwrap();
        late.bind(&SockAddr::unix(&file).unwrap()).unwrap();
        assert!(connect(&file).is_err());
        let t = std::thread::spawn(move || { std::thread::sleep(Duration::from_millis(300)); late.listen(1).unwrap(); late.accept().is_ok() });
        assert!(machine::wait(&file, || None).is_ok());
        assert!(t.join().unwrap());
        let _ = std::fs::remove_file(&file);
        assert!(machine::wait(&file, || Some("1".into())).is_err());
    }

    #[test]
    fn silent_reader_does_not_eat_memory() {
        let (out, _keep) = Out::new();
        let big = Value::String("x".repeat(1024 * 1024));
        assert_eq!((0..40).filter(|_| out.line(&big)).count(), 15);
    }
}
