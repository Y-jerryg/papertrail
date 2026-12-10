# Fonts of the web interface

The app serves these files itself (`server.enableStaticServing` in `.streamlit/config.toml`), so it looks the
same on every machine and needs no network for its fonts.

| Family | Used for | Files | Licence |
|---|---|---|---|
| IBM Plex Sans | the interface | `ibm-plex-sans-latin-400-normal`, `-400-italic`, `-500-normal`, `-600-normal` | SIL Open Font License 1.1 (`LICENSE-IBM-Plex-Sans.txt`) |
| Literata | headings and the text of the paper | `literata-latin-400-normal`, `-400-italic`, `-600-normal` | SIL Open Font License 1.1 (`LICENSE-Literata.txt`) |
| IBM Plex Mono | paper IDs and code | `ibm-plex-mono-latin-400-normal` | SIL Open Font License 1.1 (`LICENSE-IBM-Plex-Mono.txt`) |

The `.woff2` files are the Latin subsets from the Fontsource packages `@fontsource/ibm-plex-sans` 5.3.1,
`@fontsource/literata` 5.3.1 and `@fontsource/ibm-plex-mono` 5.3.2, copied unchanged on 2026-12-10.
