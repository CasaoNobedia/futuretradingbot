
import { reddit } from './redditClient';

export async function fetchTopPostsWithComments(subreddit: string, limit: number = 2) {
  console.log(`Lade Top-${limit} Hot-Posts aus r/${subreddit}...`);

  const posts = await reddit.getSubreddit(subreddit).getHot({ limit });

  const results = [];

  for (const post of posts) {
    const comments = await post.comments.fetchMore({
      amount: 10,
      skipReplies: true,
    });

    const topComments = comments
      .filter(c => !c.stickied && !c.body?.includes('[deleted]') && c.body)
      .sort((a, b) => b.ups - a.ups)
      .slice(0, 3);

    results.push({
      title: post.title,
      ups: post.ups,
      url: `https://reddit.com${post.permalink}`,
      comments: topComments.map(c => ({
        body: c.body,
        ups: c.ups,
      })),
    });
  }

  return results;
}
