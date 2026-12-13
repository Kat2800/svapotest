# Cloud District su Render

## Cosa c'è
- `site/`    il sito (index.html, store.js, cartella img/)
- `server/`  il ricevitore ordini Flask (ordini_server.py)
- `render.yaml` configurazione pronta: crea sito e server in un colpo solo

## Passi
1. Metti le foto dei prodotti in `site/img/` (kiwi-spark.png, magnum-nano.png, too-puff.png...).
2. Crea un repository GitHub (anche privato) e carica tutta la cartella `cloud-district`.
3. Su render.com: **New → Blueprint**, scegli il repository e conferma.
4. Quando ha finito, apri `cloud-district-ordini` → **Environment** → copia `ADMIN_PASSWORD`.
   Gli ordini si leggono su `https://cloud-district-ordini.onrender.com` (utente `admin`).
   Se vuoi una password tua, modificala lì e fai Save (il servizio si riavvia).
5. Il sito è su `https://cloud-district-site.onrender.com`. Se vuoi un dominio tuo: Settings → Custom Domains.
6. Prova: da telefono con i dati mobili, fai un ordine di prova e controlla che compaia nella pagina ordini.

## Da sapere
- Il server ordini ha un piano a pagamento e un disco da 1 GB, perché deve restare acceso per
  ricevere gli ordini e conservarli (controlla i prezzi attuali su render.com/pricing).
  Sul piano gratuito si addormenta e gli ordini rischiano di andare persi.
- Il broker MQTT è pubblico: chiunque conosca il topic (in `ORDER_TOPIC` e in `site/index.html`) può leggere o inviare ordini.
  Il server scarta i messaggi non validi, ma non è un canale riservato.
- `admin.html` e `upload.html` NON sono nel pacchetto: la loro password sta scritta nel codice e il catalogo
  che modificano resta solo nel browser di chi lo usa, quindi non arriverebbe ai clienti.
  Per cambiare prodotti o prezzi si modifica `DEFAULT_PRODUCTS` in `site/store.js` e si fa un nuovo deploy (push su GitHub).
