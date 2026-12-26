# What Arise changes in OpenJarvis

- **Voice assistant:** `arise listen`, `arise monitor` and `arise auto` are new. See [ARISE.md](ARISE.md).
- **Privacy:** the voice assistant uses only local models unless you allow cloud ones, and NVIDIA's hosted service is not contacted unless a key is set.
- **Name and look:** the app is called Arise, with a new icon and one green accent colour.
- **Persona:** the default assistant calls itself Arise.
- **Updates:** the desktop app no longer updates itself from OpenJarvis releases.
- **First start:** the desktop app downloads this repository into `~/new-arsie`, not OpenJarvis into `~/OpenJarvis`.
- **Sharing:** the app no longer opens the analytics and leaderboard invitation by itself. Analytics stays off unless you turn it on in `config.toml`. The leaderboard appears only if a key is set at build time.
- **Get Started page:** shows how to build from this repository instead of downloading OpenJarvis installers.
- **Small screens:** the sidebar and system panel start closed.

Changed source files say so in their first line. The main command is `arise`. Internal names (the `jarvis` command, the `openjarvis` package, the `openjarvis://` links and `~/.openjarvis`) are unchanged.
