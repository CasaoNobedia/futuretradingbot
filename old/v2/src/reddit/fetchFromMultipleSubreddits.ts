// src/reddit/fetchFromMultipleSubreddits.ts
import fs from 'fs/promises';
import { fetchTopPostsWithComments } from './fetchTopPosts';

export async function fetchFromMultipleSubreddits(limitPerSub = 2) {
  const raw = await fs.readFile('./subreddits.json', 'utf-8');
  const subreddits: string[] = JSON.parse(raw);

  const allResults = [];

  for (const subreddit of subreddits) {
    console.log(`\n>>> Subreddit: r/${subreddit}`);
    try {
      const posts = await fetchTopPostsWithComments(subreddit, limitPerSub);
      allResults.push(...posts.map(p => ({ subreddit, ...p })));
    } catch (err) {
      console.error(`❌ Fehler bei r/${subreddit}:`, err);
    }
  }

  return allResults;
}
