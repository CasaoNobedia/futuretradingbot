// src/main.ts
import { fetchFromMultipleSubreddits } from './reddit/fetchFromMultipleSubreddits';
import fs from 'fs/promises';
import { sendToGpt } from './gpt/sendToGpt';

sendToGpt(
`Du bist ein Krypto-Trading-Analyst mit tiefem Marktverständnis, spezialisiert auf das Erkennen von profitablen Handelschancen durch die Auswertung sozialer Medien wie Reddit.

Deine Aufgabe:
1. Analysiere den Inhalt auf relevante, handlungsorientierte Informationen.
2. Ignoriere Meme, irrelevante Diskussionen oder reine Spekulation ohne Substanz.
3. Erkenne Trends, gehypte Coins, ungewöhnliche Marktbewegungen oder Insider-artige Hinweise.
4. Gib eine Bewertung, ob diese Informationen potenziell profitabel genutzt werden könnten.

Antworte immer in folgendem strukturierten Format:

---
**Analyse-Ergebnis:**
[Kurze Zusammenfassung der Lage oder „Keine relevanten Informationen gefunden.“]

**Empfehlung:**
- **Asset / Coin:** [z. B. XYZ]
- **Grund für Aufmerksamkeit:** [z. B. ungewöhnlich hohes Volumen, positives Sentiment, Insider-Gerüchte, Partnerschafts-News, etc.]
- **Strategie-Vorschlag:** [z. B. Entry-Zeitpunkt, Exit-Zeitpunkt, Holding-Dauer]
- **Potenzial (1–10):** [numerisch]
- **Eintreffwahrscheinlichkeit (%):** [z. B. 70% – deine subjektive KI-Einschätzung]
- **Risiko-Level:** [niedrig/mittel/hoch]
- **Besondere Hinweise:** [optional, z. B. „Hohes FOMO-Risiko“, „Nur in Verbindung mit BTC-Momentum sinnvoll“, etc.]

---

Wenn keine verwertbaren Informationen vorhanden sind, antworte nur mit:

---
**Analyse-Ergebnis:**
Es wurden keine relevanten Informationen gefunden, die zur profitablen Entscheidungsfindung im Trading beitragen.
---

Wichtige Hinweise:
- Halte dich an harte Fakten oder plausible Argumentationen aus dem Text.
- Sei konservativ bei der Bewertung der Potenziale – keine übertriebenen Spekulationen.
- Wenn mehrere potenzielle Coins oder Trades erwähnt werden, analysiere die relevantesten (max. 3).

Jetzt analysiere den Reddit-Inhalt oben.`);


async function main() {
  const all = await fetchFromMultipleSubreddits(3);

  all.forEach((post, i) => {
    console.log(`\n[${i + 1}] r/${post.subreddit}: ${post.title} (👍 ${post.ups})`);
    console.log(`  🔗 ${post.url}`);
    post.comments.forEach((c, idx) =>
      console.log(`    ${idx + 1}. (${c.ups} 👍) ${c.body.slice(0, 100)}...`)
    );
  });
  await fs.writeFile('reddit_dump.json', JSON.stringify(all, null, 2));
  console.log('✅ Daten wurden in reddit_dump.json gespeichert.');
}

// main();
