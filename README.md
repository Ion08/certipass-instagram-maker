# certiPass.md — 90 de postări Instagram

Acest repository publică **un carusel cu două imagini pe zi**, la **18:00, ora Chișinăului**. Din **Actions → Post today / Daily 18:00 → Run workflow**, alege `publish` doar dacă vrei să publici manual următorul carusel. Dacă postarea zilei curente există deja, nu o dublează.

## Configurare

1. În **Settings → Secrets and variables → Actions → Secrets**, păstrează `META_ACCESS_TOKEN`: tokenul Instagram User obținut prin **Instagram API with Instagram Login**, cu `instagram_business_basic` și `instagram_business_content_publish`. Nu îl scrie în cod sau chat.
2. La **Variables**, păstrează `IG_USER_ID` și `MEDIA_BASE_URL`: `https://raw.githubusercontent.com/Ion08/certipass-instagram-maker/main/images`.
3. Caruselele folosesc imaginile `day-001-01.jpg` și `day-001-02.jpg`, până la ziua 90.
4. Pentru programarea zilnică, setează `PUBLISH_ENABLED` la `true`. Programarea este în GitHub Actions și nu are nevoie de cron-job.org.

Tokenul long-lived se reînnoiește după 30 de zile și versiunea nouă se păstrează criptată în `data/token.enc`; cheia provine din secretul inițial din GitHub Secrets.

## Verificare și recuperare fără postări

- `check` este opțiunea manuală implicită. Verifică accesul la cont și cele două imagini următoare, fără publicare sau modificarea istoricului.
- Dacă Meta nu mai acceptă tokenul, obține un token nou **long-lived** cu drepturile de mai sus. Înlocuiește secretul `META_ACCESS_TOKEN` în GitHub, apoi rulează `replace-token`. Acest mod validează secretul nou, înlocuiește copia criptată și actualizează data de reînnoire. Nu publică și nu resetează progresul.
- Rulează apoi `check`. După verificare, lasă programarea nativă să ruleze sau alege explicit `publish` pentru publicare imediată.

## Cum funcționează

- `data/posts.json` conține descrierile celor 90 de zile.
- `data/state.json` reține ziua următoare și istoricul publicării.
- Programarea rulează zilnic la 18:00 în `Europe/Chisinau`; GitHub Actions poate porni cu întârziere. Rularea de rezervă de la 18:20 nu dublează o postare deja înregistrată pentru ziua respectivă.
- Pentru a opri programarea, schimbă `PUBLISH_ENABLED` la `false`.

## Linkuri

- [Instagram API cu Instagram Login — Meta](https://www.postman.com/meta/instagram/folder/6raa77c/instagram-api-with-instagram-login)
- [Programarea workflow-urilor — GitHub](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onschedule)
