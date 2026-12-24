# Reel-Renderer (verbesserte Version des Skills "wealth-intelligence-reels")

Gleiche Bedienung wie im Skill (`voice-text`, `stills`, `render`), gleiche Szenen-Typen.
Neu für mehr Reichweite (22.12.2026):
- Die erste Szene ist schon im allerersten Bild voll sichtbar (Vorschaubild + sofortiger Einstieg).
- Wort-für-Wort-Untertitel (aktuelles Wort in Gold) bei hook/text/compare/list – viele schauen ohne Ton.
- Langsamer Zoom in jeder Szene und kurzer Lichtblitz beim Szenenwechsel (Bewegung hält Zuschauer).
- Kürzeres Ende, damit das Reel schneller von vorn beginnt (Wiederholungen zählen).
Aufruf: `python3 tools/reels/reel_template.py script.json render voice.mp3 out.mp4`

Regie-Prinzipien (22.12.2026, nach Disneys Animationsregeln):
- Elemente kommen gestaffelt und mit leichtem Überschwingen (Ausholen/Nachschwingen) statt mit gleichmässigem Tempo.
- Blickfang: die grosse goldene Zeile der ersten Szene leuchtet und pulsiert leicht.
- Ton: weiches „Whoosh“ bei jedem Szenenwechsel, kurzer „Pop“ bei der Quiz-Auflösung.

Quiz-Auflösung (23.12.2026): Die Antwort war in manchen Reels schon vor dem Countdown zu hören, weil eine
einzige Sprachaufnahme an der falschen Pause geschnitten wurde ("B." landete im Fragen-Clip).
Jetzt beginnt jede Quiz-Auflösung eine eigene Aufnahme: `voice-text` gibt pro Aufnahme einen Block aus
(`=== TAKE 1 of 2 ===` …), jeder Block wird einzeln bei ElevenLabs erzeugt (je generations_count 1) und
`render` bekommt die Dateien kommagetrennt: `render script.json voice1.mp3,voice2.mp3 out.mp4`.
Eine einzelne Aufnahme wird für Skripte mit Quiz abgelehnt.
