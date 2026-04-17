import puppeteer from "puppeteer";

const ACCOUNTS = ["CryptoWhale", "AltcoinDailyio", "whale_alert"];

async function scrapeTweets(username: string, tweetCount = 5) {
  const browser = await puppeteer.launch({
    headless: true, 
    args: ["--no-sandbox", "--disable-setuid-sandbox"]
  });

  const page = await browser.newPage();

  await page.setUserAgent(
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " +
    "(KHTML, like Gecko) Chrome/113.0.0.0 Safari/537.36"
  );

  const url = `https://twitter.com/${username}`;
  await page.goto(url, { waitUntil: "domcontentloaded" });

  try {
    await page.waitForSelector("article", { timeout: 15000 });
  } catch (e) {
    throw new Error(`Tweets konnten nicht geladen werden – evtl. ist das Profil geschützt oder gesperrt.`);
  }

  const tweets = await page.evaluate((maxTweets: number) => {
    const tweetNodes = Array.from(document.querySelectorAll("article"));
    const data = tweetNodes.slice(0, maxTweets).map((tweet: any) => {
      const tweetTextNode = tweet.querySelector("div[lang]");
      const text = tweetTextNode?.textContent?.trim() || "[Fehler: Kein Text]";

      const timeNode = tweet.querySelector("time");
      const timestamp = timeNode?.getAttribute("datetime") || "[kein Zeitstempel]";

      return { text, timestamp };
    });

    return data;
  }, tweetCount);

  await browser.close();
  return tweets;
}

(async () => {
  for (const user of ACCOUNTS) {
    try {
      console.log(`\n📤 Lade Tweets von @${user}...`);
      const tweets = await scrapeTweets(user, 5);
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
