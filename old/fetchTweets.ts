import axios from "axios";
import * as dotenv from "dotenv";
dotenv.config();

const APIKey= 'sDJa7k1B6KxpM5Macoiyh8PBs';
const APISecret = 'W4UIDlC9Tfuu7jNjuP4dWZl1anvMuV9lGXeFp2TfiVXl3rFGBP';
const rawToken = 'AAAAAAAAAAAAAAAAAAAAAMfj1wEAAAAA3k7s%2FzbDIpiQdX9s%2FfKtgHC5ELU%3DPqPt46rVCozAbI7kY3CZpPHteILSMAlUZxPgvAQO6SIxv1u3Uz';
const BEARER = decodeURIComponent(rawToken);
const HEADERS = { Authorization: `Bearer ${BEARER}` };

const ACCOUNTS = [
  "CryptoWhale",
  "AltcoinDailyio",
  "whale_alert"
];

// Cache für userIds
const userIdCache: Record<string, string> = {};

// Utility: Delay
function delay(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// Utility: sichere API-Anfrage mit Retry bei 429 (Rate Limit)
async function safeRequest<T>(fn: () => Promise<T>, retries = 3): Promise<T> {
  for (let i = 0; i < retries; i++) {
    try {
      return await fn();
    } catch (e: any) {
      if (e?.response?.status === 429) {
        console.warn("Rate Limit erreicht. Warte 60 Sekunden...");
        await delay(60000); // 60 Sekunden warten
      } else {
        throw e;
      }
    }
  }
  throw new Error("Request fehlgeschlagen nach mehreren Versuchen.");
}

async function getUserId(username: string): Promise<string> {
  if (userIdCache[username]) {
    return userIdCache[username];
  }
  const url = `https://api.twitter.com/2/users/by/username/${username}`;
  const res = await axios.get(url, { headers: HEADERS });
  userIdCache[username] = res.data.data.id;
  return userIdCache[username];
}

async function fetchTweets(userId: string, count = 5) {
  const url = `https://api.twitter.com/2/users/${userId}/tweets`;
  const params = {
    "max_results": count.toString(),
    "tweet.fields": "created_at,text"
  };
  const res = await axios.get(url, { headers: HEADERS, params });
  return res.data.data;
}

async function main() {
  for (const handle of ACCOUNTS) {
    try {
      const uid = await safeRequest(() => getUserId(handle));
      const tweets = await safeRequest(() => fetchTweets(uid));
      tweets.forEach((tweet: any) =>
        console.log(`[${handle}] ${tweet.created_at}: ${tweet.text}\n`)
      );
    } catch (e: any) {
      console.error(`Fehler bei ${handle}:`, e?.response?.data || e.message || e);
    }
    await delay(1500); // Kleiner Delay zwischen den Accounts
  }
}

main();
