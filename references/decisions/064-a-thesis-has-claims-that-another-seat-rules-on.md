---
status: active
areas: [core/poros/thinking, sandbox]
amends: [59]
---

## 64. A thesis has dated claims, and another seat rules on each

Settled on 1 January 2027. The owner decided that a thesis is a view with parts that can be observed, which are dated claims, and that a separate reader judges them: never the writer, and not code.
The shape of the record is public, and what a seat writes in it never is. How it works is in [the thinking side](../thinking.md#theses-claims-and-verdicts).

**What it changes in decision [59](059-the-thinking-side-is-an-agent-in-a-sandbox.md):** the agent has four more requests of Django's API. With them it writes only to this record.

**Picked by the Foreman, the agent who runs the work, and told to the owner:**

- **A thesis is about one company,** so that each claim belongs to one view of one security.
- **It is replaced and never edited,** and a claim or a verdict is not even replaced. What was believed on a day, and how surely, stays as it was. Otherwise a forward record could be made to look right afterwards. The claims of a replaced thesis are ruled on all the same, so that a seat cannot drop a claim that goes badly.
- **A seat has one current thesis about a security.** One that forgets would else write the same view again each day, and its claims would count many times. Two horizons are two claims of one thesis.
- **The judge sees neither the probability nor the view,** so that it is not led by what the writer expected. It gets the statement, the security and the two days, so a claim has to be clear from its own words.
- **The seat that wrote a thesis may not rule on its claims.** That goes by the seat's name, so a new version of it may not either.
- **“Cannot tell” is a verdict,** so that a judge is not pushed to guess.

**Weighed by the agent who built it, and why not:**

| Choice | Instead of | Because |
| --- | --- | --- |
| A claim can be ruled on once its due day has ended in New York | The close of that day's session | The end of the day is after any close, early ones too, and needs no calendar |
| | The end of the day in UTC | That is 19:00 or 20:00 in New York, where the day goes on |
| A security whose code is in doubt is taken | Refusing it, as a lookup does | A lookup needs the code to ask the provider. A thesis needs only the ID, which still means the same company, and a doubt can last until a person closes it |
| One first thesis for a seat and a security, as a unique rule in Postgres, and each replaced once at most | A column that says which one is current | It would have to be changed, and no row here ever is |
| A probability with 4 digits after the point | As many as a price has | Nobody can mean more, and it is exact all the same |

**Cost:** a wrong verdict cannot be put right, and neither can a claim with a slip in it. A judge can still rule before Poros has the day's prices, so whoever wakes it has to wait for them.
