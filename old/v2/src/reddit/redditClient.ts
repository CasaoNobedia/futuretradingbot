
import Snoowrap from 'snoowrap';
import 'dotenv/config';

export const reddit = new Snoowrap({
  userAgent: 'myTradingBot/1.0 by dein_reddit_username',
  clientId: process.env.REDDIT_CLIENT_ID!,
  clientSecret: process.env.REDDIT_CLIENT_SECRET!,
  username: process.env.REDDIT_USERNAME!,
  password: process.env.REDDIT_PASSWORD!,
});
