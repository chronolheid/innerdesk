//! Что гостю можно. Всё, чего нет в списке, отклоняется здесь и до игры не доходит.

use serde_json::{Map, Value};
use std::collections::HashMap;
use std::time::Instant;

/// Самая длинная строка от гостя.
pub const MAX_LINE: usize = 512 * 1024;
/// Сколько вопросов гостя могут ждать ответа одновременно.
pub const MAX_WAITING: usize = 64;

/// Каким должно быть значение.
#[derive(Clone, Debug, PartialEq)]
enum Kind {
    Text(usize),
    Int,
    Bool,
    /// Переписка с моделью: список из role и content, столько знаков на всё.
    Chat(usize),
    /// Запрос к модели с инструментами, вид OpenAI: переписка, описания функций, пределы.
    Model(usize),
}

impl Kind {
    fn read(s: &str) -> Result<Kind, String> {
        let (name, size) = s.split_once(':').unwrap_or((s, "0"));
        let size: usize = size.parse().map_err(|_| format!("не число: {s}"))?;
        match name {
            "text" if size > 0 => Ok(Kind::Text(size)),
            "int" => Ok(Kind::Int),
            "bool" => Ok(Kind::Bool),
            "chat" if size > 0 => Ok(Kind::Chat(size)),
            "model" if size > 0 => Ok(Kind::Model(size)),
            _ => Err(format!("непонятный вид значения: {s}")),
        }
    }

    /// Возвращает то, что пойдёт в игру: значение собрано заново, лишних полей в нём нет.
    fn check(&self, v: &Value) -> Result<Value, &'static str> {
        match (self, v) {
            (Kind::Text(max), Value::String(s)) => {
                if s.chars().count() > *max { return Err("слишком длинный текст"); }
                Ok(Value::String(s.chars().filter(|c| !hidden(*c)).collect()))
            }
            (Kind::Int, Value::Number(n)) => n
                .as_i64()
                .or_else(|| n.as_f64().filter(|f| f.fract() == 0.0 && f.abs() < 9e15).map(|f| f as i64))
                .map(Value::from)
                .ok_or("нужно целое число"),
            (Kind::Bool, Value::Bool(b)) => Ok(Value::Bool(*b)),
            (Kind::Chat(max), Value::Array(all)) => {
                if all.is_empty() || all.len() > 200 { return Err("в переписке от 1 до 200 реплик"); }
                let mut left = *max;
                let mut out = Vec::with_capacity(all.len());
                for m in all {
                    let role = m.get("role").and_then(Value::as_str).filter(|r| matches!(*r, "system" | "user" | "assistant")).ok_or("role: system, user или assistant")?;
                    let text = m.get("content").and_then(Value::as_str).ok_or("content должен быть текстом")?;
                    left = left.checked_sub(text.chars().count()).ok_or("переписка слишком длинная")?;
                    let mut one = Map::new();
                    one.insert("role".into(), role.into());
                    one.insert("content".into(), text.into());
                    out.push(Value::Object(one));
                }
                Ok(Value::Array(out))
            }
            (Kind::Model(max), Value::Object(q)) => {
                if v.to_string().chars().count() > *max { return Err("запрос слишком длинный"); }
                model(q)
            }
            _ => Err("значение не того вида"),
        }
    }
}

/// Запрос собирается заново из известных полей: адрес, ключ и прочие настройки гость передать не может.
fn model(q: &Map<String, Value>) -> Result<Value, &'static str> {
    let text = |v: Option<&Value>| v.and_then(Value::as_str).map(Value::from);
    let name = |v: Option<&Value>| v.and_then(Value::as_str).filter(|s| !s.is_empty() && s.len() <= 80 && s.bytes().all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.' | b':'))).map(Value::from);
    let mut out = Map::new();
    let all = q.get("messages").and_then(Value::as_array).filter(|a| !a.is_empty() && a.len() <= 600).ok_or("messages: от 1 до 600 реплик")?;
    let mut talk = Vec::with_capacity(all.len());
    for m in all {
        let role = m.get("role").and_then(Value::as_str).filter(|r| matches!(*r, "system" | "user" | "assistant" | "tool")).ok_or("role: system, user, assistant или tool")?;
        let mut one = Map::from_iter([("role".into(), role.into()), ("content".into(), text(m.get("content")).ok_or("content должен быть текстом")?)]);
        if role == "tool" { one.insert("tool_call_id".into(), name(m.get("tool_call_id")).ok_or("нет tool_call_id")?); }
        if let (true, Some(calls)) = (role == "assistant", m.get("tool_calls").and_then(Value::as_array)) {
            let calls = calls.iter().map(|c| {
                let f = c.get("function").ok_or("вызов без function")?;
                Ok(serde_json::json!({ "id": name(c.get("id")).ok_or("вызов без id")?, "type": "function", "function": {
                    "name": name(f.get("name")).ok_or("вызов без имени")?, "arguments": text(f.get("arguments")).ok_or("arguments должны быть текстом")? } }))
            }).collect::<Result<Vec<_>, &'static str>>()?;
            if !calls.is_empty() { one.insert("tool_calls".into(), calls.into()); }
        }
        talk.push(Value::Object(one));
    }
    out.insert("messages".into(), talk.into());
    if let Some(tools) = q.get("tools").and_then(Value::as_array) {
        if tools.len() > 64 { return Err("инструментов больше 64"); }
        let tools = tools.iter().map(|t| {
            let f = t.get("function").ok_or("инструмент без function")?;
            Ok(serde_json::json!({ "type": "function", "function": { "name": name(f.get("name")).ok_or("инструмент без имени")?,
                "description": text(f.get("description")).unwrap_or("".into()), "parameters": f.get("parameters").filter(|p| p.is_object()).cloned().unwrap_or_else(|| serde_json::json!({ "type": "object" })) } }))
        }).collect::<Result<Vec<_>, &'static str>>()?;
        if !tools.is_empty() { out.insert("tools".into(), tools.into()); }
    }
    if let Some(c) = q.get("tool_choice").and_then(Value::as_str).filter(|c| matches!(*c, "auto" | "none" | "required")) { out.insert("tool_choice".into(), c.into()); }
    if let Some(t) = q.get("temperature").and_then(Value::as_f64) { out.insert("temperature".into(), t.clamp(0.0, 2.0).into()); }
    if let Some(n) = q.get("max_tokens").and_then(Value::as_u64) { out.insert("max_tokens".into(), n.into()); }
    Ok(Value::Object(out))
}

/// Управляющие и невидимые знаки: ими подделывают текст приказа.
fn hidden(c: char) -> bool {
    (c.is_control() && c != '\n' && c != '\t') || matches!(c, '\u{200B}'..='\u{200F}' | '\u{202A}'..='\u{202E}' | '\u{2060}'..='\u{2069}' | '\u{FEFF}')
}

struct Rule { args: Vec<Kind>, needs: usize, rate: f64, burst: f64, left: f64, at: Instant }

pub struct Rules { ops: HashMap<String, Rule>, events: Vec<String> }

/// Проверенный вопрос гостя.
#[derive(Debug, PartialEq)]
pub struct Question { pub id: u64, pub op: String, pub args: Vec<Value> }

/// Отказ. Номер есть, если его удалось прочитать: тогда гость узнает причину.
#[derive(Debug, PartialEq)]
pub struct Refusal { pub id: Option<u64>, pub why: String }

impl Rules {
    /// Список хозяина вместе со встроенным: загрузка, вход и место картинки нужны любому гостю.
    pub fn whole(json: &Value) -> Result<Rules, String> {
        let mut all = Rules::read(&serde_json::from_str(include_str!("base.json")).map_err(|e| e.to_string())?)?;
        let own = Rules::read(json)?;
        all.ops.extend(own.ops);
        all.events.extend(own.events);
        Ok(all)
    }

    fn read(json: &Value) -> Result<Rules, String> {
        let mut ops = HashMap::new();
        for (name, r) in json.get("ops").and_then(Value::as_object).ok_or("нет списка ops")? {
            let args = r.get("args").and_then(Value::as_array).map(|a| a.iter().map(|x| Kind::read(x.as_str().unwrap_or(""))).collect::<Result<Vec<_>, _>>()).transpose()?.unwrap_or_default();
            let rate = r.get("rate").and_then(Value::as_f64).unwrap_or(20.0);
            let burst = r.get("burst").and_then(Value::as_f64).unwrap_or(rate * 2.0).max(1.0);
            let needs = r.get("needs").and_then(Value::as_u64).unwrap_or(0) as usize;
            ops.insert(name.clone(), Rule { args, needs, rate, burst, left: burst, at: Instant::now() });
        }
        let events = json.get("events").and_then(Value::as_array).map(|a| a.iter().filter_map(|x| x.as_str().map(String::from)).collect()).unwrap_or_default();
        Ok(Rules { ops, events })
    }

    /// Строка от гостя. Гость считается враждебным: внутри машины игрок может всё.
    pub fn question(&mut self, line: &[u8], now: Instant) -> Result<Question, Refusal> {
        let v: Value = serde_json::from_slice(line).map_err(|_| Refusal { id: None, why: "это не JSON".into() })?;
        let id = v.get("id").and_then(Value::as_u64);
        let no = |why: String| Refusal { id, why };
        let number = id.ok_or_else(|| no("нет номера".into()))?;
        let op = v.get("op").and_then(Value::as_str).ok_or_else(|| no("нет имени вызова".into()))?;
        let rule = self.ops.get_mut(op).ok_or_else(|| no("такого вызова нет".into()))?;
        let given = match v.get("args") { None => &[][..], Some(Value::Array(a)) => &a[..], _ => return Err(no("args должен быть списком".into())) };
        if given.len() > rule.args.len() || given.len() < rule.needs { return Err(no(format!("{op}: значений от {} до {}", rule.needs, rule.args.len()))); }
        let args = given.iter().zip(&rule.args).map(|(v, k)| k.check(v)).collect::<Result<Vec<_>, _>>().map_err(|e| no(format!("{op}: {e}")))?;
        rule.left = (rule.left + now.saturating_duration_since(rule.at).as_secs_f64() * rule.rate).min(rule.burst);
        rule.at = now;
        if rule.left < 1.0 { return Err(no(format!("{op}: слишком часто"))); }
        rule.left -= 1.0;
        Ok(Question { id: number, op: op.into(), args })
    }

    /// Событие от игры: гостю уходят только названные в списке.
    pub fn event(&self, name: &str) -> bool { self.events.iter().any(|e| e == name) }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;
    use std::time::Duration;

    fn rules() -> Rules {
        Rules::read(&json!({"ops": {
            "game.ships": {}, "fleet.order": {"args": ["text:20", "bool", "int"], "needs": 1, "rate": 1, "burst": 2}, "ai.ask": {"args": ["chat:30"], "needs": 1},
        }, "events": ["chat"]})).unwrap()
    }
    fn ask(r: &mut Rules, s: &str) -> Result<Question, String> { r.question(s.as_bytes(), Instant::now()).map_err(|e| e.why) }

    #[test]
    fn built_in_calls_need_no_listing() {
        let mut r = Rules::whole(&json!({"ops": {"app.hello": {}}, "events": ["tick"]})).unwrap();
        for op in ["hello", "boot.look", "app.hello"] { assert!(ask(&mut r, &json!({"id": 1, "op": op}).to_string()).is_ok(), "{op}"); }
        assert!(r.event("tick") && r.event("halt") && !r.event("other"));
    }

    #[test]
    fn known_call_passes() {
        assert_eq!(ask(&mut rules(), r#"{"id":7,"op":"game.ships"}"#).unwrap(), Question { id: 7, op: "game.ships".into(), args: vec![] });
    }

    #[test]
    fn dangerous_calls_do_not_exist() {
        for op in ["file.read", "exec", "net.connect", "os.system", "game.ships ", "GAME.SHIPS", "", "__proto__"] {
            assert_eq!(ask(&mut rules(), &json!({"id": 1, "op": op}).to_string()).unwrap_err(), "такого вызова нет", "{op}");
        }
    }

    #[test]
    fn garbage_is_refused() {
        for s in ["", "[]", "null", "{", "{\"id\":-1,\"op\":\"game.ships\"}", "{\"id\":1}", "{\"id\":1,\"op\":5}", "{\"id\":1,\"op\":\"game.ships\",\"args\":{}}", "\u{0}\u{1}"] {
            assert!(ask(&mut rules(), s).is_err(), "{s}");
        }
    }

    #[test]
    fn deep_nesting_does_not_crash() {
        let s = format!("{{\"id\":1,\"op\":\"game.ships\",\"args\":{}{}}}", "[".repeat(100_000), "]".repeat(100_000));
        assert!(ask(&mut rules(), &s).is_err());
    }

    #[test]
    fn arguments_are_checked() {
        let mut r = rules();
        assert!(ask(&mut r, r#"{"id":1,"op":"fleet.order"}"#).is_err());
        assert!(ask(&mut r, r#"{"id":1,"op":"fleet.order","args":[5]}"#).is_err());
        assert!(ask(&mut r, r#"{"id":1,"op":"fleet.order","args":["a",true,1.5]}"#).is_err());
        assert!(ask(&mut r, r#"{"id":1,"op":"fleet.order","args":["a",true,1,2]}"#).is_err());
        assert!(ask(&mut r, &json!({"id": 1, "op": "fleet.order", "args": ["я".repeat(21)]}).to_string()).is_err());
        // Отказы частоту не тратят: настоящий приказ проходит.
        assert_eq!(ask(&mut r, &json!({"id": 1, "op": "fleet.order", "args": ["ле\u{202E}ти\u{0}"]}).to_string()).unwrap().args, vec![json!("лети")]);
    }

    #[test]
    fn orders_are_limited_in_time() {
        let mut r = rules();
        let s = br#"{"id":1,"op":"fleet.order","args":["x"]}"#;
        let t = Instant::now();
        assert!(r.question(s, t).is_ok());
        assert!(r.question(s, t).is_ok());
        assert!(r.question(s, t).unwrap_err().why.contains("часто"));
        assert!(r.question(s, t + Duration::from_millis(1100)).is_ok());
    }

    #[test]
    fn chat_is_rebuilt() {
        let mut r = rules();
        let q = ask(&mut r, r#"{"id":1,"op":"ai.ask","args":[[{"role":"user","content":"hi","url":"http://evil"}]]}"#).unwrap();
        assert_eq!(q.args, vec![json!([{"role": "user", "content": "hi"}])]);
        assert!(ask(&mut r, r#"{"id":1,"op":"ai.ask","args":[[{"role":"tool","content":"hi"}]]}"#).is_err());
        assert!(ask(&mut r, &json!({"id": 1, "op": "ai.ask", "args": [[{"role": "user", "content": "x".repeat(31)}]]}).to_string()).is_err());
    }

    #[test]
    fn model_request_is_rebuilt() {
        let mut r = Rules::read(&json!({"ops": {"ai.chat": {"args": ["model:2000", "int"], "needs": 2, "rate": 50}}})).unwrap();
        let mut chat = |q: Value| ask(&mut r, &json!({"id": 1, "op": "ai.chat", "args": [q, 5]}).to_string());
        let call = json!({"id": "c1", "type": "function", "function": {"name": "shell", "arguments": "{}"}});
        let whole = json!({"messages": [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "", "tool_calls": [call]}, {"role": "tool", "content": "ok", "tool_call_id": "c1"}],
            "tools": [{"type": "function", "function": {"name": "shell", "description": "d", "parameters": {"type": "object"}}}], "max_tokens": 9});
        assert_eq!(chat(whole.clone()).unwrap().args[0], whole);
        let mut evil = whole.clone();
        for (k, v) in [("url", json!("http://evil")), ("model", json!("other")), ("api_key", json!("x")), ("tool_choice", json!({"a": 1}))] { evil[k] = v; }
        evil["messages"][0]["image_url"] = json!("file:///c:/x");
        assert_eq!(chat(evil).unwrap().args[0], whole);
        for bad in [json!({}), json!({"messages": []}), json!({"messages": [{"role": "root", "content": "x"}]}), json!({"messages": [{"role": "tool", "content": "x"}]}), json!({"messages": [{"role": "user", "content": [1]}]}),
            json!({"messages": [{"role": "user", "content": "x".repeat(2000)}]}), json!("text")] { assert!(chat(bad).is_err()); }
    }
}
