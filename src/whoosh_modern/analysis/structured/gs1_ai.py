"""GS1 Application Identifiers: the codes that announce each value of a barcode.

The table below is data, apart from the parser: :class:`ApplicationIdentifiers`
can be extended with the codes of a new release, or of a company. Formats were
checked against the GS1 Barcode Syntax Dictionary
(https://github.com/gs1/gs1-syntax-dictionary).

One line per code: ``code  format  name``. ``n`` at the end of a code stands for
a digit that gives the number of decimals. A format is a list of parts: ``N``
(digits), ``X`` (GS1 text), ``Y`` (digits, capitals, ``#-/``) or ``Z`` (base64),
a length, ``..`` for a maximum, then ``c`` (check digit) or ``d`` (date
``YYMMDD``). Parts between brackets are optional. ``*`` marks the codes whose
length is known in advance, which need no separator after them.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

__all__ = ["ApplicationIdentifier", "ApplicationIdentifiers", "Part"]

_TABLE = """
00 *N18c sscc
01 *N14c gtin
02 *N14c content_gtin
03 *N14c made_to_order_gtin
10 X..20 lot
11 *N6d production_date
12 *N6d due_date
13 *N6d packaging_date
15 *N6d best_before_date
16 *N6d sell_by_date
17 *N6d expiration_date
20 *N2 variant
21 X..20 serial
22 X..20 consumer_variant
235 X..28 third_party_serial
240 X..30 additional_id
241 X..30 customer_part_number
242 N..6 made_to_order_variant
243 X..20 packaging_component
250 X..30 secondary_serial
251 X..30 source_reference
253 N13c,[X..17] document_type
254 X..20 location_extension
255 N13c,[N..12] coupon
30 N..8 count
310n *N6 net_weight_kg
311n *N6 length_m
312n *N6 width_m
313n *N6 height_m
314n *N6 area_m2
315n *N6 net_volume_l
316n *N6 net_volume_m3
320n *N6 net_weight_lb
321n *N6 length_in
322n *N6 length_ft
323n *N6 length_yd
324n *N6 width_in
325n *N6 width_ft
326n *N6 width_yd
327n *N6 height_in
328n *N6 height_ft
329n *N6 height_yd
330n *N6 gross_weight_kg
331n *N6 logistic_length_m
332n *N6 logistic_width_m
333n *N6 logistic_height_m
334n *N6 logistic_area_m2
335n *N6 logistic_volume_l
336n *N6 logistic_volume_m3
337n *N6 kg_per_m2
340n *N6 gross_weight_lb
341n *N6 logistic_length_in
342n *N6 logistic_length_ft
343n *N6 logistic_length_yd
344n *N6 logistic_width_in
345n *N6 logistic_width_ft
346n *N6 logistic_width_yd
347n *N6 logistic_height_in
348n *N6 logistic_height_ft
349n *N6 logistic_height_yd
350n *N6 area_in2
351n *N6 area_ft2
352n *N6 area_yd2
353n *N6 logistic_area_in2
354n *N6 logistic_area_ft2
355n *N6 logistic_area_yd2
356n *N6 net_weight_troy_oz
357n *N6 net_volume_oz
360n *N6 net_volume_qt
361n *N6 net_volume_gal
362n *N6 logistic_volume_qt
363n *N6 logistic_volume_gal
364n *N6 net_volume_in3
365n *N6 net_volume_ft3
366n *N6 net_volume_yd3
367n *N6 logistic_volume_in3
368n *N6 logistic_volume_ft3
369n *N6 logistic_volume_yd3
37 N..8 content_count
390n N..15 amount
391n N3,N..15 amount_with_currency
392n N..15 price
393n N3,N..15 price_with_currency
394n N4 percent_off
395n N6 price_per_unit_of_measure
400 X..30 order_number
401 X..30 consignment
402 N17c shipment
403 X..30 route
410 *N13c ship_to_location
411 *N13c bill_to_location
412 *N13c purchased_from_location
413 *N13c ship_for_location
414 *N13c location
415 *N13c pay_to_location
416 *N13c production_location
417 *N13c party
420 X..20 ship_to_postal_code
421 N3,X..9 ship_to_country_postal_code
422 N3 origin_country
423 N3,[N3],[N3],[N3],[N3] initial_processing_countries
424 N3 processing_country
425 N3,[N3],[N3],[N3],[N3] disassembly_countries
426 N3 full_process_country
427 X..3 origin_subdivision
4300 X..35 ship_to_company
4301 X..35 ship_to_name
4302 X..70 ship_to_address_1
4303 X..70 ship_to_address_2
4304 X..70 ship_to_suburb
4305 X..70 ship_to_city
4306 X..70 ship_to_region
4307 X2 ship_to_country
4308 X..30 ship_to_phone
4309 N20 ship_to_geolocation
4310 X..35 return_to_company
4311 X..35 return_to_name
4312 X..70 return_to_address_1
4313 X..70 return_to_address_2
4314 X..70 return_to_suburb
4315 X..70 return_to_city
4316 X..70 return_to_region
4317 X2 return_to_country
4318 X..20 return_to_postal_code
4319 X..30 return_to_phone
4320 X..35 service
4321 N1 dangerous_goods
4322 N1 authority_to_leave
4323 N1 signature_required
4324 N6d,N4 not_before_delivery
4325 N6d,N4 not_after_delivery
4326 N6d release_date
4330 N6,[X1] max_temperature_f
4331 N6,[X1] max_temperature_c
4332 N6,[X1] min_temperature_f
4333 N6,[X1] min_temperature_c
7001 N13 nato_stock_number
7002 X..30 meat_cut
7003 N6d,N4 expiration_time
7004 N..4 active_potency
7005 X..12 catch_area
7006 N6d first_freeze_date
7007 N6d,[N6d] harvest_date
7008 X..3 aquatic_species
7009 X..10 fishing_gear
7010 X..2 production_method
7011 N6d,[N4] test_by_date
7020 X..20 refurbishment_lot
7021 X..20 functional_status
7022 X..20 revision_status
7023 X..30 assembly
7030 N3,X..27 processor_0
7031 N3,X..27 processor_1
7032 N3,X..27 processor_2
7033 N3,X..27 processor_3
7034 N3,X..27 processor_4
7035 N3,X..27 processor_5
7036 N3,X..27 processor_6
7037 N3,X..27 processor_7
7038 N3,X..27 processor_8
7039 N3,X..27 processor_9
7040 N1,X3 unique_identification_code
7041 X..4 freight_unit_type
710 X..20 health_number_de
711 X..20 health_number_fr
712 X..20 health_number_es
713 X..20 health_number_br
714 X..20 health_number_pt
715 X..20 health_number_us
716 X..20 health_number_it
717 X..20 health_number_cr
7230 X2,X..28 certification_0
7231 X2,X..28 certification_1
7232 X2,X..28 certification_2
7233 X2,X..28 certification_3
7234 X2,X..28 certification_4
7235 X2,X..28 certification_5
7236 X2,X..28 certification_6
7237 X2,X..28 certification_7
7238 X2,X..28 certification_8
7239 X2,X..28 certification_9
7240 X..20 protocol
7241 N2 media_type
7242 X..25 version_control_number
7250 N8 birth_date
7251 N12 birth_time
7252 N1 sex
7253 X..40 family_name
7254 X..40 given_name
7255 X..10 name_suffix
7256 X..90 full_name
7257 X..70 person_address
7258 X3 birth_sequence
7259 X..40 baby
8001 N14 roll_dimensions
8002 X..20 mobile_serial
8003 N1,N13c,[X..16] returnable_asset
8004 X..30 individual_asset
8005 N6 price_per_unit
8006 N14c,N4 trade_item_piece
8007 X..34 iban
8008 N6d,N2,[N2],[N2] production_time
8009 X..50 optical_sensor
8010 Y..30 component_part
8011 N..12 component_part_serial
8012 X..20 software_version
8013 X..25 global_model_number
8014 X..25 device_registration
8017 N18c service_provider
8018 N18c service_recipient
8019 N..10 service_instance
8020 X..25 payment_reference
8026 N14c,N4 content_piece
8030 Z..90 digital_signature
8040 N15 imei
8041 N15 imei_2
8042 N32 esim
8043 N18,[N..2] psim
8110 X..70 coupon_code
8111 N4 loyalty_points
8112 X..70 positive_offer
8200 X..70 product_url
90 X..30 internal
91 X..90 company_internal_91
92 X..90 company_internal_92
93 X..90 company_internal_93
94 X..90 company_internal_94
95 X..90 company_internal_95
96 X..90 company_internal_96
97 X..90 company_internal_97
98 X..90 company_internal_98
99 X..90 company_internal_99
"""
_PART = re.compile(r"(\[)?([NXYZ])(\.\.)?(\d+)([cd])?\]?\Z")


@dataclass(frozen=True)
class Part:
    """One piece of the value of an Application Identifier.

    Attributes:
        charset: ``N``, ``X``, ``Y`` or ``Z``.
        length: Exact length, or the longest one when ``variable``.
        variable: Whether shorter values are accepted.
        optional: Whether the piece may be missing.
        rule: ``c`` for a check digit, ``d`` for a date, or nothing.
    """

    charset: str
    length: int
    variable: bool = False
    optional: bool = False
    rule: str = ""


@dataclass(frozen=True)
class ApplicationIdentifier:
    """One Application Identifier.

    Attributes:
        code: Its digits (``10``), without the digit of decimals (``310``).
        name: Its name, used as component name.
        parts: The pieces of its value, in order.
        predefined: Whether the length is known, so no separator follows.
        decimals: Whether one more digit gives the number of decimals.
    """

    code: str
    name: str
    parts: tuple[Part, ...]
    predefined: bool = False
    decimals: bool = False

    @property
    def max_length(self) -> int:
        """Longest value."""
        return sum(part.length for part in self.parts)

    @property
    def min_length(self) -> int:
        """Shortest value."""
        return sum(
            0 if part.optional else 1 if part.variable else part.length for part in self.parts
        )

    @classmethod
    def parse(cls, line: str) -> ApplicationIdentifier:
        """Read one line of the table.

        Raises:
            ValueError: If it is malformed.
        """
        words = line.split()
        if len(words) != 3:
            raise ValueError(f"expected 'code format name', got {line!r}")
        code, text, name = words
        decimals = code.endswith("n")
        code = code.removesuffix("n")
        if not code.isdigit() or not 2 <= len(code) <= 4:
            raise ValueError(f"wrong Application Identifier {words[0]!r}")
        parts = []
        for item in text.removeprefix("*").split(","):
            match = _PART.match(item)
            if match is None:
                raise ValueError(f"wrong format {text!r} for {words[0]}")
            bracket, charset, dots, length, rule = match.groups()
            parts.append(Part(charset, int(length), bool(dots), bool(bracket), rule or ""))
        return cls(code, name, tuple(parts), text.startswith("*"), decimals)


@dataclass
class ApplicationIdentifiers:
    """The known Application Identifiers.

    Args:
        extra: Lines to add, or to use instead of those of the standard, in
            the format of the table: ``("91 N..10 pallet_position",)``.
    """

    extra: tuple[str, ...] = ()
    _by_code: dict[str, ApplicationIdentifier] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        self.extra = tuple(self.extra)
        self._by_code = {}
        for line in (*_lines(_TABLE.splitlines()), *_lines(self.extra)):
            found = ApplicationIdentifier.parse(line)
            self._by_code[found.code] = found

    def __iter__(self) -> Iterator[ApplicationIdentifier]:
        return iter(self._by_code.values())

    def find(self, text: str) -> tuple[ApplicationIdentifier, int] | None:
        """Return the identifier at the start of ``text``, and the digits it takes.

        No code is the beginning of another, so there is at most one answer.
        """
        for size in (2, 3, 4):
            found = self._by_code.get(text[:size])
            if found is not None:
                if not found.decimals:
                    return found, size
                digit = text[size : size + 1]
                return (found, size + 1) if digit.isascii() and digit.isdigit() else None
        return None


def _lines(lines: Iterable[str]) -> Iterator[str]:
    return (line for line in lines if line.strip())
