Output assets/demo.gif

Set Shell "zsh"
Set FontSize 15
Set Width 1400
Set Height 760
Set Padding 24
Set Margin 16
Set MarginFill "#1e1e2e"
Set BorderRadius 10
Set WindowBar Colorful
Set Theme "Catppuccin Mocha"
Set TypingSpeed 40ms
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

# 1. Version & help
Type "resmi-gazete-cli --version"
Enter
Sleep 1.2s

Type "resmi-gazete-cli --help"
Enter
Sleep 2.5s

# 2. Daily gazette filtered by category
Type "clear"
Enter
Sleep 300ms

Type "# Günün Resmi Gazete yönetmelikleri"
Enter
Type `resmi-gazete-cli daily -c "Yönetmelik"`
Enter
Sleep 4s

# 3. Daily gazette JSON output
Type "clear"
Enter
Sleep 300ms

Type "# JSON formatında çıktı"
Enter
Type `resmi-gazete-cli daily -c "Yönetmelik" -j`
Enter
Sleep 3.5s

# 4. Archive search (Rich table)
Type "clear"
Enter
Sleep 300ms

Type "# Arşivde anahtar kelime ve mevzuat türü ile arama"
Enter
Type `resmi-gazete-cli search -k "vergi" -t "teblig" -l 4`
Enter
Sleep 4.5s

# 5. Archive search (Markdown export)
Type "clear"
Enter
Sleep 300ms

Type "# Markdown formatında arama sonuçları"
Enter
Type `resmi-gazete-cli search -k "yapay zeka" -l 3 -f md`
Enter
Sleep 4s
