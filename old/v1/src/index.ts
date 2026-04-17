import { ACCOUNTS } from "./config/accounts";
import { scrapeTweets } from "./scraper/ScrapeTweets";
import { Tweet } from "./types/Tweet";

(async () => {
  for (const user of ACCOUNTS) {
    try {
      console.log(`\n📤 Lade Tweets von @${user}...`);
      const tweets: Tweet[] = await scrapeTweets(user, 5);

      tweets.forEach((t, i) => {
        console.log(`${i + 1}. [${t.timestamp}] ${t.text}\n`);
      });

    } catch (e) {
      if (e instanceof Error) {
        console.error(`❌ Fehler bei @${user}: ${e.message}`);
      } else {
        console.error(`❌ Fehler bei @${user}: Unbekannter Fehler`, e);
      }
    }
  }
})();
