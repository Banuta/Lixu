# Clip promo AI Colors (Remotion)

Clip vertical 1080×1920 (9:16), 30 fps, ~15 secunde, pentru TikTok / Reels / Shorts.

## Pornire

Ai nevoie de [Node.js](https://nodejs.org) 18+.

```bash
cd video
npm install
npm run studio   # previzualizare în browser, cu timeline
npm run render   # face out/aicolors-promo.mp4
```

## Ce poți schimba ușor

- **Textele și culorile**: `src/content.json` (întrebarea de început, evenimentele din joc
  cu culoarea și efectul lor: `pulse`, `flash` sau `wave`, lista de dispozitive, finalul).
- **Durata scenelor**: constantele de sus din `src/AiColorsPromo.tsx` (în cadre; 30 = o secundă).
- **Tastatura**: `src/Keyboard.tsx`.

Fără internet sau într-un container, poți folosi un Chrome deja instalat:
`REMOTION_CHROME=/cale/catre/chrome npm run render`.

## Editare TikTok: ACE pentru skin de 10€ (`AceEdit`)

Pune clipul original în `public/tiktok/original.mp4` (nu e salvat în git), apoi:

```bash
npx remotion render AceEdit out/ace-raw.mp4
ffmpeg -i out/ace-raw.mp4 -c:v libx264 -crf 20 -pix_fmt yuv420p -movflags +faststart \
  -af "loudnorm=I=-14:TP=-1.5:LRA=11" -c:a aac -b:a 192k out/ace-tiktok.mp4
```

Momentele kill-urilor sunt în `KILLS`, în `src/tiktok/AceEdit.tsx`.
