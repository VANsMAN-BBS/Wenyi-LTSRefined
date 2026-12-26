//! Shared `srcset` parser for EPUB image references.

// Read URL/descriptor pairs. Commas inside a data URL belong to the URL.
pub(crate) fn srcset(mut value: &str) -> impl Iterator<Item = (&str, &str)> {
    fn space(c: char) -> bool {
        matches!(c, '\t' | '\n' | '\x0c' | '\r' | ' ')
    }
    std::iter::from_fn(move || {
        value = value.trim_start_matches(|c| space(c) || c == ',');
        if value.is_empty() {
            return None;
        }
        let end = value.find(space).unwrap_or(value.len());
        let (reference, remaining) = value.split_at(end);
        if reference.ends_with(',') {
            value = remaining;
            return Some((reference.trim_end_matches(','), ""));
        }
        let (descriptor, next) = remaining.split_once(',').unwrap_or((remaining, ""));
        value = next;
        Some((reference, descriptor.trim_matches(space)))
    })
}

#[cfg(test)]
mod tests {
    use super::srcset;

    #[test]
    fn srcset_preserves_commas_inside_data_uris() {
        assert_eq!(
            srcset("data:image/png;base64,AAAA 1x, cover.png 2x, fallback.png, x.png")
                .collect::<Vec<_>>(),
            [
                ("data:image/png;base64,AAAA", "1x"),
                ("cover.png", "2x"),
                ("fallback.png", ""),
                ("x.png", ""),
            ],
        );
    }
}
