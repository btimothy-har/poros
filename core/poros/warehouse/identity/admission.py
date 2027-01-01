"""Which of the provider's codes may be admitted. `references/identity.md` lists the checks."""

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

from poros.warehouse.identity.landed import IdMapping, Listing
from poros.warehouse.identity.models import Code
from poros.warehouse.identity.register import Check, Newcomer, NotAdmittedError, admit_all

_COMMON_STOCK = "Common Stock"
_ETF = "ETF"
# The provider has one exchange under two names, AMEX and NYSE MKT.
_MAIN_EXCHANGES = {"NYSE", "NASDAQ", "NYSE ARCA", "NYSE MKT", "AMEX", "BATS"}


@dataclass(frozen=True)
class Admitted:
    security_id: int
    is_new: bool


@dataclass(frozen=True)
class Admission:
    """One mapping, with the symbol list of its day, and what is admitted from them."""

    mapping: IdMapping
    listings: Mapping[str, Collection[Listing]]
    since: datetime | None = None
    reason: str | None = None
    _places: dict[str, list[str]] = field(init=False, default_factory=dict)

    def __post_init__(self) -> None:
        for code, figis in self.mapping.observation.figis.items():
            for figi in figis:
                if figi is not None:
                    self._places.setdefault(figi, []).append(code)

    def admit(
        self, codes: Iterable[str], *, etfs: Collection[str] = (), look: bool = False
    ) -> dict[str, Admitted | NotAdmittedError]:
        """Admit the codes that pass the checks, in this order, and say of the others what they
        fail. With `look` nothing is admitted.

        A security that has this code and FIGI already is left as it is.
        """
        held = _held_now()
        results: dict[str, Admitted | NotAdmittedError] = {}
        newcomers = []
        for code in codes:
            shown = self.mapping.observation.figis.get(code, frozenset())
            # A code whose rows disagree is checked like a new one, and fails.
            figi = next(iter(shown)) if len(shown) == 1 else None
            if security_id := held.get((code, figi)):
                results[code] = Admitted(security_id, is_new=False)
                continue
            try:
                newcomer = self._newcomer(code, as_etf=code in etfs)
            except NotAdmittedError as error:
                results[code] = error
                continue
            newcomers.append(newcomer)
        issued = admit_all(
            newcomers,
            at=self.mapping.observation.at,
            since=self.since,
            reason=self.reason,
            look=look,
        )
        for newcomer, result in zip(newcomers, issued, strict=True):
            results[newcomer.code] = (
                Admitted(result, is_new=True) if isinstance(result, int) else result
            )
        return results

    def _newcomer(self, code: str, *, as_etf: bool) -> Newcomer:
        self._check_listing(code, as_etf=as_etf)
        # A CIK that the rows disagree on is left out, like one that is not there.
        ciks = self.mapping.ciks.get(code, frozenset())
        cik = next(iter(ciks)) if len(ciks) == 1 else None
        return Newcomer(code, self._checked_figi(code), cik)

    def _check_listing(self, code: str, *, as_etf: bool) -> None:
        listings = self.listings.get(code)
        if not listings:
            raise NotAdmittedError(Check.NOT_LISTED, "the symbol list does not have it")
        wanted = _ETF if as_etf else _COMMON_STOCK
        for listing in listings:
            if listing.type != wanted:
                hint = ", and it was not named with --etf" if listing.type == _ETF else ""
                raise NotAdmittedError(
                    Check.ANOTHER_TYPE,
                    f"the symbol list has it as {listing.type or 'no type'}, not {wanted}{hint}",
                )
            if listing.exchange not in _MAIN_EXCHANGES:
                raise NotAdmittedError(
                    Check.ANOTHER_EXCHANGE,
                    f"it trades on {listing.exchange}, which is not a main exchange"
                    if listing.exchange
                    else "the symbol list has no exchange for it",
                )

    def _checked_figi(self, code: str) -> str:
        """The one FIGI that the code shows, which is on no other code.

        So an observation of the same mapping finds the security just as it was admitted.
        """
        shown = self.mapping.observation.figis.get(code)
        if shown is None:
            raise NotAdmittedError(Check.NOT_IN_MAPPING, "the mapping does not have it")
        if len(shown) > 1:
            values = ", ".join(sorted(figi or "no FIGI" for figi in shown))
            raise NotAdmittedError(Check.TWO_FIGIS, f"its rows in the mapping disagree: {values}")
        [figi] = shown
        if figi is None:
            raise NotAdmittedError(Check.NO_FIGI, "the mapping has no FIGI for it")
        if others := sorted(set(self._places[figi]) - {code}):
            raise NotAdmittedError(
                Check.FIGI_ON_TWO_CODES, f"its FIGI, {figi}, is also on {', '.join(others)}"
            )
        return figi


def _held_now() -> dict[tuple[str, str | None], int]:
    """The security that has a code and a FIGI now, by both."""
    held = Code.objects.filter(until=None, security__keys__kind="figi", security__keys__until=None)
    rows = held.values_list("code", "security__keys__value", "security_id")
    return {(code, figi): security_id for code, figi, security_id in rows}
