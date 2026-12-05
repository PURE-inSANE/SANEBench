# example/purebasic-hello

Minimalbeispiel einer Community-Extension: ein Item, das ein PureBasic-
Konsolenprogramm mit der Ausgabe `Hallo` verlangt.

```powershell
# prüfen
.\.venv\Scripts\python.exe -m sanebench ext validate extensions/example/purebasic-hello

# ohne Freigabe: exec-Item wird als skipped gemeldet
.\.venv\Scripts\python.exe -m sanebench run --extensions example/purebasic-hello --categories coding --limit 1

# mit Freigabe ausführen (Code vorher lesen!)
.\.venv\Scripts\python.exe -m sanebench run --extensions example/purebasic-hello --allow-untrusted
```

Die Kategorie erscheint im Report getrennt als `example/purebasic-hello`;
Item-IDs lauten `example.purebasic-hello.hello`. Der Core-Score bleibt
unberührt.
