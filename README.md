# Carlore bot

Maakt elke dag automatisch een Reel over een klassieke auto voor **@carlore.daily** en post die op Instagram.

## Hoe het werkt

Elke dag rond 13:00 (Belgische tijd) maakt de workflow **Daily Reel** de video en om 16:00 wordt hij gepost:

1. **Onderwerp**: het volgende onderwerp uit `topics.txt`.
2. **Script**: Claude schrijft een script van 30 tot 40 seconden, met een hook, het verhaal en een vraag aan de kijker.
3. **Stem**: Kokoro, een gratis open-source AI-stem, leest het script voor.
4. **Beeld**: per zin kiest Claude wat er getoond moet worden. Gaat het over de auto zelf, dan zoekt de bot vrije video's en foto's van die exacte auto op Wikimedia Commons. Gaat het over iets rond de auto (een rally, een fabriek, een race), dan zoekt hij een passende stockvideo op Pixabay. Claude bekijkt elke video en elke foto en keurt alles af wat niet de juiste auto toont. Makers worden vermeld in de caption.
5. **Montage**: verticale video van 1080x1920 met een langzame zoom, een titel en ondertitels woord per woord.
6. **Preview**: de video verschijnt op `https://carloredaily.github.io/carlore-bot/`.
7. **Posten**: de dagelijkse run post automatisch om 16:00. Handmatige testruns posten niet; die post je met **Publish latest Reel**.

**Kosten:** GitHub, de stem, de foto's en Instagram zijn gratis. Alleen Claude kost iets, naar schatting $1 tot $2 per maand.

## Eenmalige installatie

### 1. Repository openbaar maken
GitHub Pages, waarop de preview staat, is op een gratis account alleen beschikbaar voor openbare repositories. Instagram heeft ook een openbare link naar de video nodig.

Ga naar **Settings > General > Danger Zone > Change visibility > Public**. Er staan geen wachtwoorden in de code. Die zitten in Secrets en blijven geheim.

### 2. Pages aanzetten
Ga naar **Settings > Pages > Build and deployment > Source** en kies **GitHub Actions**.

### 3. Claude API-sleutel
1. Maak een account op https://console.anthropic.com met het Gmail-adres van Carlore Daily.
2. Ga naar **Billing** en koop het minimum aan tegoed ($5). Dat is genoeg voor enkele maanden.
3. Ga naar **API keys > Create key** en kopieer de sleutel.
4. Ga in GitHub naar **Settings > Secrets and variables > Actions > New repository secret**. Naam: `ANTHROPIC_API_KEY`, waarde: de sleutel.

### 4. Pixabay (gratis, voor bewegend beeld)
Maak een account op https://pixabay.com en open https://pixabay.com/api/docs/. Je sleutel staat bij de parameter **key**. Voeg die toe als secret `PIXABAY_API_KEY`. Zonder die sleutel gebruikt de bot alleen Wikimedia. Een Pexels-sleutel (`PEXELS_API_KEY`) werkt ook, als je er een hebt.

### 5. Eerste testvideo
Ga naar **Actions > Daily Reel > Run workflow**. Na ongeveer 10 minuten staat de video op de preview-pagina.

### 6. Instagram-toegang
1. Ga naar https://developers.facebook.com, log in en kies **My Apps > Create App**. Kies het use case **Manage messaging & content on Instagram**.
2. Open in de app **Instagram > API setup with Instagram login**.
3. Klik bij **Generate access tokens** op **Add account** en log in met @carlore.daily. Geef de toestemmingen `instagram_business_basic` en `instagram_business_content_publish`.
4. Kopieer de token en voeg die toe als secret `IG_ACCESS_TOKEN`.

De token is 60 dagen geldig. De bot verlengt hem bij elke post. Als Instagram ooit een nieuwe token teruggeeft, zie je dat als waarschuwing in de workflow. Vervang dan de secret.

### 7. Eerste week: nakijken
Bekijk elke dag de preview-pagina. Is de video goed? Ga dan naar **Actions > Publish latest Reel > Run workflow**. Dat werkt ook in de GitHub-app op je gsm.

### 8. Volledig automatisch
Automatisch posten staat aan. Wil je het pauzeren? Ga naar **Settings > Secrets and variables > Actions > Variables** en maak `AUTO_PUBLISH` aan met waarde `false`. Verwijder die variabele om weer automatisch te posten.

## Aanpassen

- **Onderwerpen**: pas `topics.txt` aan, met één onderwerp per regel.
- **Eén keer een eigen onderwerp**: vul bij **Run workflow** het veld *topic* in.
- **Muziek**: zet rechtenvrije mp3's in `assets/music/`.
- **Stem**: maak bij Variables `TTS_VOICE` aan (bv. `am_fenrir`, `bm_george` of `bm_fable`).
