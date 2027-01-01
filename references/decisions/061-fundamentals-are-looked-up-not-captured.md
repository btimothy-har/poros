---
status: active
areas: [core/poros/thinking, core/poros/warehouse/capture, core/poros/warehouse/providers, sandbox]
amends: [23, 59]
---

## 61. Fundamentals are looked up when a seat asks, and not captured

The owner decided on 1 January 2027 that a company's fundamentals are a tool for a seat, through Django, and are not captured in bulk. Every answer that is fetched is filed. How it works is in
[the thinking side](../thinking.md#looking-up-a-company).

- **Why:** data stays thin (decision [13](013-data-stays-thin.md)). Nothing is stored or modelled before a seat wants it, and what it did want is kept as it came.
- **What it changes in decision [23](023-capture-is-a-fixed-list-of-requests.md):** a request is also made outside the fixed list of the daily run. It still takes no free-form text: the seat gives a security's ID, and Django the code.
- **What it changes in decision [59](059-the-thinking-side-is-an-agent-in-a-sandbox.md):** the agent has a second request of Django's API beside the plan. It can spend call units with it, within a day's budget, and change nothing else.

**Weighed by the agent who built it, and why not:**

| Choice | Instead of | Because |
| --- | --- | --- |
| A kind of dataset of its own, beside the daily ones | An entry in `DATASETS` | That is built around a session, and the daily run and the loaders go through all of it. An entry there would be captured in bulk |
| Folders by security ID | Folders by day | A lookup looks for one security's newest answer. A code can be reused, and an ID never is |
| A part named by a list of keys | The provider's own filter, or one text with a separator | The filter costs the same and would file only a part. With a separator some keys could not be named |
| A part that is too long comes as its own list | Cutting it off | What is cut off is no longer what the provider said |
| Every number as a text | JSON numbers as the provider sent them | Most programs read a JSON number as a float, and lose digits |
| A failed request counts | Counting only answers | The budget is never passed by mistake |

**Cost, accepted knowingly:** how a company's numbers stood on a day when nobody asked is lost for good. And the service that serves the API now holds the provider's key and the archive.
