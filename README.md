# Super Sort Of Official FNFK Patch Notes Viewer

Static site: every Path of Exile 2 1.0 patch note line, searchable, with compare and build planning.

- `index.html`: the app
- `data/notes.json`: parsed patch notes (currently a community translation of the Chinese client's notes; replace when GGG's official notes are out)
- `data/asclayout.json`: pre-1.0 ascendancy layouts from Path of Building

No build step. Deploy the folder as is (for example `npx vercel --prod`, or import the repo in Vercel).

Off claude.ai, builds and stars are saved in the browser only.
