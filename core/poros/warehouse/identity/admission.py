"""Which of the provider's codes may be admitted. `references/identity.md` lists the checks."""

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import datetime

from poros.warehouse.identity.landed import IdMapping, Listing
from poros.warehouse.identity.models import Code
from poros.warehouse.identity.register import RefusedError, admit

_COMMON_STOCK = "Common Stock"
_ETF = "ETF"
_MAIN_EXCHANGES = {"NYSE", "NASDAQ", "NYSE ARCA", "NYSE MKT", "BATS"}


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

    def admit(self, code: str, *, as_etf: bool) -> Admitted:
        """Admit a code that passes the checks, or raise RefusedError with the one it fails.

        A security that has this code and FIGI already is left as it is.
        """
        shown = self.mapping.observation.figis.get(code, frozenset())
        if len(shown) == 1:
            [figi] = shown
            if figi and (security_id := _holder(code, figi)):
                return Admitted(security_id, is_new=False)
        self._check_listing(code, as_etf=as_etf)
        # A CIK that the rows disagree on is left out, like one that is not there.
        ciks = self.mapping.ciks.get(code, frozenset())
        security_id = admit(
            code,
            figi=self._checked_figi(code),
            cik=next(iter(ciks)) if len(ciks) == 1 else None,
            at=self.mapping.observation.at,
            since=self.since,
            reason=self.reason,
        )
        return Admitted(security_id, is_new=True)

    def _check_listing(self, code: str, *, as_etf: bool) -> None:
        listings = self.listings.get(code)
        if not listings:
            raise RefusedError("the symbol list does not have it")
        wanted = _ETF if as_etf else _COMMON_STOCK
        for listing in listings:
            if listing.type != wanted:
                hint = ", and it was not named with --etf" if listing.type == _ETF else ""
                raise RefusedError(
                    f"the symbol list has it as {listing.type or 'no type'}, not {wanted}{hint}"
                )
            if listing.exchange not in _MAIN_EXCHANGES:
                raise RefusedError(
                    f"it trades on {listing.exchange}, which is not a main exchange"
                    if listing.exchange
                    else "the symbol list has no exchange for it"
                )

    def _checked_figi(self, code: str) -> str:
        """The one FIGI that the code shows, which is on no other code.

        So an observation of the same mapping finds the security just as it was admitted.
        """
        shown = self.mapping.observation.figis.get(code)
        if shown is None:
            raise RefusedError("the mapping does not have it")
        if len(shown) > 1:
            values = ", ".join(sorted(figi or "no FIGI" for figi in shown))
            raise RefusedError(f"its rows in the mapping disagree: {values}")
        [figi] = shown
        if figi is None:
            raise RefusedError("the mapping has no FIGI for it")
        if others := sorted(set(self._places[figi]) - {code}):
            raise RefusedError(f"its FIGI, {figi}, is also on {', '.join(others)}")
        return figi


def _holder(code: str, figi: str) -> int | None:
    """The security that has both now."""
    held = Code.objects.filter(
        code=code,
        until=None,
        security__keys__kind="figi",
        security__keys__value=figi,
        security__keys__until=None,
    )
    return held.values_list("security_id", flat=True).first()
