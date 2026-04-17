// src/gpt/sendToGpt.ts
import fs from 'fs/promises';
import { OpenAI } from 'openai';
import 'dotenv/config';

const openai = new OpenAI({
  apiKey: process.env.OPENAI_API_KEY 
});

export async function sendToGpt(promptPrefix = "Analysiere die Reddit-Daten:") {
  const raw = await fs.readFile('reddit_dump.json', 'utf-8');
  const redditData = JSON.parse(raw);

  // 👉 in Klartext umwandeln (optional: komprimieren)
  const text = redditData.map((post: any) => {
    return `r/${post.subreddit}: ${post.title} (👍 ${post.ups})\n` +
           `URL: ${post.url}\n` +
           post.comments.map((c: any) =>
             `  - (${c.ups}👍) ${c.body.slice(0, 300)}`
           ).join("\n");
  }).join("\n\n---\n\n");

  const fullPrompt = `${promptPrefix}\n\n${text}`;

  const completion = await openai.chat.completions.create({
    model: "gpt-4o",
    messages: [
      { role: "system", content: "Du bist ein Krypto-Analyst. Fasse Trends, Meinungen und Chancen aus Reddit zusammen." },
      { role: "user", content: fullPrompt }
    ],
    temperature: 0.7
  });

  console.log("💬 GPT Antwort:\n", completion.choices[0].message.content);
}
