# Portable Neovim Config

This is a Neovim 0.13 configuration packaged with its plugins, Tree-sitter
parsers, queries, and blink.cmp native fuzzy matcher.

Use `<leader>e` to open the current file's directory with the built-in directory
browser. In the listing, `<CR>` opens an entry, `-` opens the parent directory,
`a` / `o` open vertical / horizontal splits, and `R` reloads the listing.
`<C-^>` returns to the previous file. Directory listings are read-only; file
creation, renaming, and deletion use external tools rather than Neo-tree.

Release archives are offline bundles for Linux glibc x86_64/aarch64, macOS
arm64, and Windows x86_64. Extract an archive as the `nvim` directory under
your Neovim configuration directory. The archive does not include the
Neovim executable.

Each target has two profiles:

- `core` is the existing lightweight archive. Its name and contents remain
  compatible and it contains no formatter or LSP assets.
- `full` adds the target-compatible tools and `tool-manifest.json`. The
  archive name ends in `-full.tar.zst`.

Use `<leader>fm` for formatting. The resolver checks project tools, `mise`,
and `PATH` before using tools from a full bundle. The manifest reports every
tool as `bundled`, `external`, or `unsupported`; it never hides a platform
difference.

| Target | Bundled in `full` | External | Unsupported |
| --- | --- | --- | --- |
| Linux x86_64 gnu | `stylua`, `rustfmt`, `gofmt`, `shfmt`, `rust-analyzer`, `tombi` | Node, Prettier, Prettierd, Node-based LSPs, Java/Nushell/Hyprland tools | LuaLS |
| Linux aarch64 gnu | `stylua`, `rustfmt`, `gofmt`, `shfmt`, `tombi` | Node, Prettier, Prettierd, Node-based LSPs, Java/Nushell/Hyprland tools | LuaLS, rust-analyzer |
| macOS arm64 | All listed formatter/LSP assets, including Node, Prettier, Prettierd, LuaLS, rust-analyzer, Tombi, vtsls, and Vue LSP | Java/Nushell/Hyprland tools | None of the listed assets |
| Windows x86_64 | All listed formatter/LSP assets, including Node, Prettier, Prettierd, LuaLS, rust-analyzer, Tombi, vtsls, and Vue LSP | Java/Nushell/Hyprland tools | None of the listed assets |

The `*-gnu` bundles target glibc hosts. The `*-musl` bundles target musl-based
hosts such as Alpine; the release table above shows the tool support shared by
both Linux variants.

Java support still requires `jdtls`, Java 21 or newer, and Maven or Gradle
project tooling. The full bundle does not include those project dependencies.

## Build Tools and Plugin Pins

Build-host Neovim and Tree-sitter CLI default to the latest stable releases,
resolved at install time and verified against official release SHA-256 digests.
CI uses the latest supported runner images and stable Zig release; Python stays
within the project's supported range. Plugin commits remain pinned in
`nvim-pack-lock.json`, and full-profile tools remain pinned in
`build/tool-assets.json`. Plugins with stable SemVer tags pin the highest tag;
plugins without stable tags pin the default-branch commit as a development
fallback, not a stable guarantee. Blink tracks the existing 1.x range with
the plugin rev and native version updated together.

Refresh pins with `uv run --locked nvim-bundle update-pins` (use `--check`
for a no-write drift report).
