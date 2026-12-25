# Spuštění (jen jednou)

1. Na github.com vytvoř nový **veřejný** repozitář, např. `technovinky`.
2. Nahraj `index.html`, `style.css`, `app.js`, `data.json`, `sources.json`, `update.py`
   (**Add file → Upload files**).
3. **Settings → Pages → Source:** vyber **GitHub Actions**.
4. **Add file → Create new file**, jako název napiš `.github/workflows/update.yml`,
   vlož obsah souboru `update.yml` a ulož.
5. Záložka **Actions → Aktualizace webu**: počkej na zelenou fajfku.
   Adresa webu je v **Settings → Pages**.

Potom už se web aktualizuje sám každý den.

# Jak se vybírá
- Vítěz měsíce se během měsíce může měnit, jak přibývají recenze. Po skončení měsíce zůstane v archivu.
- Zajímavosti se vybírají podle klíčových slov v titulku a popisu (seznam je v `update.py`).
- Zdroje se mění v `sources.json`.

# Když něco chybí
Otevři **Actions**, poslední běh a krok **Stáhnout data**. Uvidíš, který zdroj
selhal nebo kolik položek přidal.
