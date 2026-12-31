# Topaz.
![](./img/TopazLogo128.webp)

Topaz is a feature-rich and versatile tool meant to help people make ranking videos and texts.
It serves as a follow up to rkf, an old bash script of mine, and rkall, the tool I used to render a five hour long ranking video.
The main difference with RKF is that Topaz is meant to be compatible with more than just one medium: instead of just text, you can also do CSVs, Videos, and perhaps even more later.

Both of these tools were made ages ago. Rkall was an absolute horror in terms of code and I plan on taking that codebase to my grave, and rkf was pretty decent at what it did, but I couldn't just continue with a bash script to make the ambitious plans and ideas I had for this. This really went through too many WIPs that were too ambitious (initally i wanted to make a tool with GUI in rust...), so I decided to focus on what I really personally needed: a CLI, exports, and more consistent data.

## Why "Topaz"?
- I like stones. I mainly thought of pink and white topaz, associated with focus, truth, clear thinking and love. Precisely what I want when making a ranking and not going through painstakingly repetitive video editing / fiddling with text.
- Topaz is a cool word. It sounds very elegant.
- I like the character Topaz from HSR
- Insert extra bullshit here 🗣️

## Quick guide

### Installation on Nix
Using the `flake.nix` from this repo, you can add it to your own `flake.nix` in your configuration.
Example from my own flake.nix configuration:
```nix
{
      inputs = {
        nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
        topaz = {
          url = "github:ashasndr/Topaz";
          inputs.nixpkgs.follows = "nixpkgs";
        };
      };
    
      outputs = {self,topaz,...}: {
          nixosConfigurations.nixos = nixpkgs.lib.nixosSystem {
            system = "x86_64-linux";
    
            modules = [
                ./configuration.nix
                home-manager.nixosModules.home-manager
    
                ({ pkgs, ... }: {
                    environment.systemPackages = [
                        topaz.packages.x86_64-linux.default
                    ];
                })
            ];
        };
    };
}
```

### Running topaz

```bash
nix develop
# you can also create a pip / uv environment for yourself if you prefer that, check flake.nix for the packages used.
./topaz --help
```

Without nix: `PYTHONPATH=src python3 -m topaz <command>`.

### Commands

Four subcommands share the same flags. Lowercase is input, uppercase is outputs:

| flag | meaning |
|---|---|
| `-c` / `-f FILE` | Read raw input from the clipboard / a file (`-` = stdin) |
| `-d FILE` | Read a dataset csv (`-` = stdin) |
| `-C` / `-F FILE` | Write text output to the clipboard / a file (`-` = stdout) |
| `-V FILE` | Render video output to a file |
| `-D FILE` | write the dataset csv |
| `-p NAME` | Source profile |
| `-x NAME` | Exporting profile |
| `--month YYYY-MM` | keep rows whose `date_field` falls in that month. (also supplies a default title, like express title in the old version) |
| `--title`, `--subtitle` | strings available to templates |
| `--no-progress` | disable the progress bar (also `TOPAZ_NO_PROGRESS=1`; bars only show on a terminal anyway) |

- `topaz import -p ncs -f dump.tsv -D out.csv`: parse raw input into a dataset.
- `topaz rank -p ncs -f dump.tsv -x ncs-emoji -C`: import, score in `$EDITOR`, render. `-r` resumes the last buffer, `--no-ties` skips the tie prompt.
- `topaz export -d out.csv -x ncs-plain -F ranking.md`: render a dataset again without re-ranking.
- `topaz download -d out.csv -p ncs`: download the first youtube search results for each track, cached in `~/.cache/topaz` (needs `yt-dlp`).
- `topaz export -d out.csv -x my-video -V ranking.mp4`: cut a clip from each downloaded song and concatenate them into one ranking video with text

Each `-x` applies to every `-F`/`-C` that follows it, so one profile can write multiple targets at once (`-x ncs-emoji -CF ranking.md`). a target typed before any `-x` fills the first export that has none of its own. 

An export with no target writes to stdout when it is the only one.

### Scoring in the editor

`rank` writes a buffer with one line per entry:

```
Artist - Title | 6.7/10 - some reasoning saying that wow this song is pretty good
```

By default this buffer is in `~/.cache/topaz/last/buffer.txt`

Fill in `<score>/<max> - <reasoning>` after the `|`. Leave it fully empty to skip this specific entry. Lines that do not parse come back marked `#!! <error>` and the editor reopens until the buffer is clean. 

Ties are resolved by a prompt in the terminal, and it can be disabled with `--no-ties` which keeps the order they came in the buffer. `-r` reopens the last buffer instead of importing.

### TOML Config files

Profiles are TOML files in `$TOPAZ_PROFILES_DIR` (default `~/.config/topaz/profiles`), split into `sources/` and `exports/`. A bare name resolves to `<dir>/<kind>/<name>.toml`.

A name containing `/` or ending in `.toml` is used as a literal path. names starting with `_` are private: they can only be reached through `extends` in other config files, never selected with `-p`/`-x`.

To use the profiles bundled in this repo:
```bash
export TOPAZ_PROFILES_DIR="$PWD/profiles"
```

#### Existing examples
For all of these profiles, there are examples readily available in `profiles/` in the repo.
- [Import/source](./profiles/sources/ncs.toml)
- [Export](./profiles/exports/ncs-emoji.toml)
- [Export with split aggregate for InternetSounds](./profiles/exports/ncs-split.toml)
- [Video export](./profiles/exports/ncs-vid.toml)

#### Source profiles (`sources/`)

Describe how raw input becomes a dataset:

| key | meaning |
|---|---|
| `extends` | parent profile, merged key by key. Goes only up to one level of extension. |
| `name` | Display name, available as `{source}` in templates |
| `delimiter` | field separator of the raw input (default tab, from google sheets copy pastes) |
| `list_separator` | joiner for list fields in csv output (default ` \| `) |
| `columns` | required. column names in input order. use `_` to discard a column you don't have any use for |
| `has_header` | skip the first row if true |
| `date_field` | column `--month` filters on |
| `[fields.<name>]` | `split = " \| "` makes a cell a list, `strip = false` keeps whitespace |
| `[derived.<name>]` | `from = "Column"`, `map = { value = "result" }`, `default = "..."`: exact-match lookup that adds a field |
| `[[filters]]` | `field`, `exclude = [...]` (exact values) and `exclude_match = [...]` (regexes); matching rows are dropped |
| `[ranking]` | `min_score`, `max_score`, `step`, plus `[[ranking.bands]]` with `from`/`to`/`label` covering the whole range. bands feed the `{band}` template name |
| `[resolve]` | free-form table carried on the profile (e.g. channel preference order) |


#### Export profiles (`exports/`)

Describes how a dataset becomes text/dc-style markdown:

| key | meaning |
|---|---|
| `[export.text]` `format` | required; template rendered once per entry |
| `band_separator` | rendered whenever the band changes |
| `[export.text.prepend]` / `[export.text.append]` | `file` renders once before/after all entries, `band` renders on band changes |
| `[[export.text.aggregates]]` | `name`, `stat` (`mean`, `median`, `min`, `max`, `count`, `sum`), `field`, optional `where = { Column = "value" }`; exposed as `{name}` in templates |

Video export profiles carry `[export.video]` instead of `[export.text]`. They cut a `ms_per_track`-long clip into each downloaded track, concatenate the clips in ranking order, and render the elements as an ASS (yes, that's the name of it) overlay timed to those clips. The dataset needs the fields the elements reference (e.g. `Colour` for `ncs-vid`).

Clips start at `clip_start_s`, or when the profile sets `ms_before_drop`, that many milliseconds before the detected drop. Drop detection (`src/topaz/drop.py`) runs once per track on the first video export and caches the result as `drop_ms` in the media cache (`~/.cache/topaz/media.json`). Tracks where no drop was found keep `clip_start_s`. 

If you ever wish to override a detection, hand-edit `drop_ms` in the record (a hand-set value is never overwritten), and delete `analyzed_at` and `drop_ms` from a record to force re-analysis.

This is still in an early stage and more features may get added in the near future.

#### Template names

`{Name}` substitutes a value, `{Artists:join(", ")}` joins a list field, `{avg_score:.1f}` formats a number, `{{` and `}}` are literal braces

`{?name}...{/}` renders its content only when the `name` variable is non-empty: `None`, `""` and `[]` count as empty. Useful for optional lines, e.g. `{?subtitle}\n-# {subtitle}{/}` adds the subtitle line only when a subtitle was given. This doesn't handle nesting and an unknown name or a missing `{/}` results in an error.

- Per entry: every column and derived field, plus `Score`, `Reasoning`, `Placement`, `band`
- Everywhere: `title`, `subtitle`, `source`, `count`, `avg_score`, `min_score`, `max_score`, `step`, and any extra aggregate names

Unknown names fail at load time.

## Credits
This project uses the following open-source libraries and utilities, and research papers:

- **[Librosa](https://librosa.org/)** – Audio and music analysis
- **[NumPy](https://numpy.org/)** – Efficient numerical computing in Python
- **[Pytest](https://pytest.org/)** - Python test suite
- **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** - Downloading tracks and videos
- **[nix](https://nixos.org/)** - Isolated shells and development environments
- Yadati et al.: "Detecting Drops in Electronic Dance Music: Content based approaches to a socially significant music event"
