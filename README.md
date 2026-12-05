# x-feed

A plain timeline of posts from a few X accounts, with no replies and no X account needed.

- **Page:** https://ortutt.github.io/x-feed/
- **Accounts:** edit `config.json` (handle, display name, colour). The page updates itself after the next run.
- **Updates:** `.github/workflows/update.yml` runs every 30 minutes, fetches each account's RSS (FxTwitter first, then Nitter instances) and writes `data/feed.json`. Run it by hand under **Actions → Update feed → Run workflow**.
- **If an account stops updating:** a yellow note appears on the page. Add or reorder sources in `config.json` (`{handle}` is replaced by the username).
- Set `include_retweets` to `true` in `config.json` to also show reposts.
