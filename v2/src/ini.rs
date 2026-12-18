//! Connects: the text of a desktop entry or a Quadlet unit → sections of keys.
//!
//! Both formats are "INI" as systemd and the XDG spec define it: `[Section]`
//! headers, `Key=Value` lines, `#` and `;` comments. A key may repeat (Quadlet's
//! `Secret=`), so values are kept in order.

use std::collections::BTreeMap;

/// A parsed file: section name → key → values in file order.
#[derive(Debug, Default, Clone, PartialEq, Eq)]
pub struct Ini {
    sections: BTreeMap<String, BTreeMap<String, Vec<String>>>,
}

/// A line that is neither a section, a key, a comment nor blank.
#[derive(Debug, Clone, PartialEq, Eq, thiserror::Error)]
#[error("line {line}: not a [section] or key=value: {text:?}")]
pub struct ParseError {
    /// 1-based line number.
    pub line: usize,
    /// The offending line.
    pub text: String,
}

impl Ini {
    /// Parses `text`. Keys before any section header are an error, as in systemd.
    pub fn parse(text: &str) -> Result<Self, ParseError> {
        let mut ini = Ini::default();
        let mut current: Option<String> = None;
        for (i, raw) in text.lines().enumerate() {
            let line = raw.trim();
            if line.is_empty() || line.starts_with('#') || line.starts_with(';') {
                continue;
            }
            let err = || ParseError { line: i + 1, text: raw.to_string() };
            if let Some(name) = line.strip_prefix('[').and_then(|l| l.strip_suffix(']')) {
                current = Some(name.to_string());
                ini.sections.entry(name.to_string()).or_default();
                continue;
            }
            let (Some(section), Some((key, value))) = (&current, line.split_once('=')) else {
                return Err(err());
            };
            let key = key.trim();
            if key.is_empty() {
                return Err(err());
            }
            ini.sections
                .entry(section.clone())
                .or_default()
                .entry(key.to_string())
                .or_default()
                .push(value.trim().to_string());
        }
        Ok(ini)
    }

    /// The last value of `key` in `section` (later lines win, as in systemd).
    #[must_use]
    pub fn get(&self, section: &str, key: &str) -> Option<&str> {
        self.all(section, key).last().map(String::as_str)
    }

    /// Every value of `key` in `section`, in file order.
    #[must_use]
    pub fn all(&self, section: &str, key: &str) -> &[String] {
        self.sections.get(section).and_then(|s| s.get(key)).map_or(&[], Vec::as_slice)
    }

    /// The keys of `section` that start with `prefix`.
    pub fn keys_with<'a>(&'a self, section: &str, prefix: &'a str) -> impl Iterator<Item = &'a str> {
        self.sections
            .get(section)
            .into_iter()
            .flat_map(|s| s.keys())
            .filter(move |k| k.starts_with(prefix))
            .map(String::as_str)
    }

    /// Whether the file has `section`.
    #[must_use]
    pub fn has(&self, section: &str) -> bool {
        self.sections.contains_key(section)
    }
}

/// Splits a desktop entry's `Exec=` into arguments (XDG quoting rules) and
/// drops field codes (`%f`, `%U`, ...) and Flatpak's `@@`/`@@u` markers.
#[must_use]
pub fn exec_args(exec: &str) -> Vec<String> {
    let mut args = Vec::new();
    let mut cur = String::new();
    let mut in_word = false;
    let mut quoted = false;
    let mut chars = exec.chars();
    while let Some(c) = chars.next() {
        match c {
            '"' => {
                quoted = !quoted;
                in_word = true;
            }
            '\\' if quoted => {
                if let Some(n) = chars.next() {
                    cur.push(n);
                }
            }
            c if c.is_whitespace() && !quoted => {
                if in_word {
                    args.push(std::mem::take(&mut cur));
                    in_word = false;
                }
            }
            c => {
                cur.push(c);
                in_word = true;
            }
        }
    }
    if in_word {
        args.push(cur);
    }
    args.retain(|a| !is_field_code(a) && a != "@@" && a != "@@u");
    for a in &mut args {
        *a = a.replace("%%", "%");
    }
    args
}

fn is_field_code(arg: &str) -> bool {
    let b = arg.as_bytes();
    b.len() == 2 && b[0] == b'%' && b"fFuUdDnNickvm".contains(&b[1])
}

#[cfg(test)]
mod tests {
    use super::*;
    use proptest::prelude::*;

    #[test]
    fn parses_sections_and_repeats() {
        let ini = Ini::parse("# c\n[Unit]\nDescription = Jupyter\n[Container]\nSecret=a\nSecret=b,type=env\n")
            .expect("valid");
        assert_eq!(ini.get("Unit", "Description"), Some("Jupyter"));
        assert_eq!(ini.all("Container", "Secret"), ["a", "b,type=env"]);
        assert_eq!(ini.get("Unit", "Nope"), None);
    }

    #[test]
    fn key_outside_section_is_an_error_with_line() {
        let err = Ini::parse("\nName=x\n").expect_err("no section");
        assert_eq!(err.line, 2);
    }

    #[test]
    fn exec_drops_field_codes_and_flatpak_markers() {
        assert_eq!(
            exec_args("/usr/bin/flatpak run --branch=stable org.chromium.Chromium @@u %U @@"),
            ["/usr/bin/flatpak", "run", "--branch=stable", "org.chromium.Chromium"]
        );
        assert_eq!(exec_args(r#"sh -c "echo \"hi\" 100%%""#), ["sh", "-c", r#"echo "hi" 100%"#]);
        assert_eq!(exec_args("steam steam://rungameid/620"), ["steam", "steam://rungameid/620"]);
    }

    proptest! {
        #[test]
        fn parse_never_panics(s in "\\PC*") {
            let _ = Ini::parse(&s);
            let _ = exec_args(&s);
        }

        #[test]
        fn plain_words_round_trip(words in prop::collection::vec("[a-zA-Z0-9/._:-]{1,12}", 0..8)) {
            prop_assert_eq!(exec_args(&words.join(" ")), words);
        }
    }
}
