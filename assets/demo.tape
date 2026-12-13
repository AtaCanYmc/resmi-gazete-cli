Output assets/demo.gif

Set Shell "zsh"
Set FontSize 15
Set Width 1400
Set Height 780
Set Padding 24
Set Margin 16
Set MarginFill "#1e1e2e"
Set BorderRadius 10
Set WindowBar Colorful
Set Theme "Catppuccin Mocha"
Set TypingSpeed 35ms
Set Framerate 24

Hide
Type `export PATH="$PWD/.venv/bin:$PATH"`
Enter
Type `setopt INTERACTIVE_COMMENTS`
Enter
Type `PROMPT='%F{cyan}❯%f '`
Enter
Type "clear"
Enter
Sleep 500ms
Show

# 1. rgazete CLI v2 — Version & Help
Type "# rgazete CLI v2 — Sürüm ve komut ağacı"
Enter
Type "rgazete --version"
Enter
Sleep 1s

Type "rgazete --help"
Enter
Sleep 2.5s

# 2. Environment & Archive Diagnostics (doctor)
Type "clear"
Enter
Sleep 300ms

Type "# Ortam, opsiyonel eklentiler ve yerel arşiv tanısı"
Enter
Type "rgazete doctor"
Enter
Sleep 2.8s

# 3. Today's Gazette filtered by category
Type "clear"
Enter
Sleep 300ms

Type "# Günün Resmî Gazete yönetmelikleri (rgazete today)"
Enter
Type `rgazete today -c "Yönetmelik"`
Enter
Sleep 3.8s

# 4. Search with Rich table
Type "clear"
Enter
Sleep 300ms

Type "# Mevzuat türü ve anahtar kelime ile arama"
Enter
Type `rgazete search -k "vergi" -t "teblig" -l 4`
Enter
Sleep 4s

# 5. Gazette Watch — Sector presets & rules
Type "clear"
Enter
Sleep 300ms

Type "# Otomatik mevzuat takibi ve sektörel paketler (watch)"
Enter
Type "rgazete watch install banking --db /tmp/rg_demo.db"
Enter
Sleep 2s

Type "rgazete watch list --db /tmp/rg_demo.db"
Enter
Sleep 2.2s

# 6. Shell completion & Archive status
Type "clear"
Enter
Sleep 300ms

Type "# Kabuk otomatik tamamlama ve arşiv durumu"
Enter
Type "rgazete completion zsh"
Enter
Sleep 1.5s

Type "rgazete archive status --db /tmp/rg_demo.db"
Enter
Sleep 2.5s
