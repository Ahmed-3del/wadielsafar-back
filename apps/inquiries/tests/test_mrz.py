from datetime import date

import pytest

from apps.inquiries.services.mrz import check_digit, find_td3, parse_td3

# The ICAO 9303 specimen passport (Anna Maria Eriksson of Utopia): a made-up
# person, so no real data is involved.
LINE1 = "P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<"
LINE2 = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"


def line2(number="L898902C3", nationality="UTO", birth="740812", sex="F", expiry="120415"):
    """A second MRZ line with every check digit computed, for cases the
    specimen does not cover."""
    optional = "<" * 14
    head = (
        number.ljust(9, "<")
        + str(check_digit(number.ljust(9, "<")))
        + nationality
        + birth
        + str(check_digit(birth))
        + sex
        + expiry
        + str(check_digit(expiry))
        + optional
        + "<"
    )
    composite = head[0:10] + head[13:20] + head[21:43]
    return head + str(check_digit(composite))


def test_check_digits_match_the_icao_specimen():
    assert check_digit("L898902C3") == 6
    assert check_digit("740812") == 2
    assert check_digit("120415") == 9
    # The composite: number, birth and expiry with their digits, and the
    # optional data with its own.
    assert check_digit("L898902C36" + "7408122" + "1204159ZE184226B<<<<<1") == 0


def test_the_helper_builds_lines_that_check():
    result = parse_td3(LINE1, line2())
    assert result.all_checks_pass


def test_reads_every_field_of_the_specimen():
    result = parse_td3(LINE1, LINE2)

    assert result.surname == "ERIKSSON"
    assert result.given_names == "ANNA MARIA"
    assert result.passport_number == "L898902C3"
    assert result.nationality == "UTO"
    assert result.issuing_country == "UTO"
    assert result.date_of_birth == date(1974, 8, 12)
    assert result.expiry_date == date(2012, 4, 15)
    assert result.sex == "F"
    assert result.checks == {
        "passport_number": True,
        "date_of_birth": True,
        "expiry_date": True,
        "composite": True,
    }
    assert result.all_checks_pass


def test_as_dict_gives_iso_dates_and_the_lines_read():
    data = parse_td3(LINE1, LINE2).as_dict()

    assert data["date_of_birth"] == "1974-08-12"
    assert data["expiry_date"] == "2012-04-15"
    assert data["mrz"] == [LINE1, LINE2]
    assert data["all_checks_pass"] is True


def test_letters_read_for_digits_are_put_right_by_position():
    # O for 0 and I for 1 in the dates, 0 for O in the nationality.
    misread = "L898902C36UT07408I22F12O4159ZE184226B<<<<<10"

    result = parse_td3(LINE1, misread)

    assert result.nationality == "UTO"
    assert result.date_of_birth == date(1974, 8, 12)
    assert result.expiry_date == date(2012, 4, 15)
    assert result.all_checks_pass
    assert result.lines[1] == LINE2


def test_digits_read_for_letters_in_a_name_are_put_right():
    result = parse_td3("P<UTOER1KSS0N<<ANNA<MAR1A<<<<<<<<<<<<<<<<<<<", LINE2)

    assert result.surname == "ERIKSSON"
    assert result.given_names == "ANNA MARIA"


def test_one_look_alike_in_the_passport_number_is_repaired_by_its_check_digit():
    # The number mixes letters and digits, so position alone cannot say; the
    # check digit can.
    misread = "LB98902C36UTO7408122F1204159ZE184226B<<<<<10"

    result = parse_td3(LINE1, misread)

    assert result.passport_number == "L898902C3"
    assert result.checks["passport_number"]
    assert result.all_checks_pass


def test_a_field_that_does_not_check_is_reported_not_hidden():
    # 13 August read where the check digit says 12.
    misread = "L898902C36UTO7408132F1204159ZE184226B<<<<<10"

    result = parse_td3(LINE1, misread)

    assert result.date_of_birth == date(1974, 8, 13)
    assert result.checks["date_of_birth"] is False
    assert result.checks["composite"] is False
    assert result.checks["passport_number"] is True
    assert not result.all_checks_pass


@pytest.mark.parametrize(
    ("birth", "expected"),
    [("850101", date(1985, 1, 1)), ("100101", date(2010, 1, 1)), ("991231", date(1999, 12, 31))],
)
def test_a_two_digit_birth_year_is_never_in_the_future(birth, expected):
    assert parse_td3(LINE1, line2(birth=birth)).date_of_birth == expected


def test_expiry_dates_are_this_century():
    assert parse_td3(LINE1, line2(expiry="350101")).expiry_date == date(2035, 1, 1)


def test_an_impossible_date_is_left_empty():
    result = parse_td3(LINE1, line2(birth="741332"))
    assert result.date_of_birth is None


def test_an_unspecified_sex_is_left_empty():
    assert parse_td3(LINE1, line2(sex="<")).sex == ""


def test_short_reads_are_padded_with_filler():
    # OCR often drops the trailing filler of line 1.
    result = parse_td3("P<UTOERIKSSON<<ANNA<MARIA", LINE2)

    assert result.given_names == "ANNA MARIA"
    assert len(result.lines[0]) == 44


def test_finds_the_mrz_among_the_rest_of_the_page():
    texts = [
        "PASSPORT / UTOPIA",
        "Surname",
        "ERIKSSON",
        "Date of birth",
        "12 AUG 1974",
        LINE1,
        LINE2,
    ]

    result = find_td3(texts)

    assert result is not None
    assert result.surname == "ERIKSSON"
    assert result.all_checks_pass


def test_joins_a_line_ocr_broke_at_the_filler():
    texts = ["P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<", "<<<<<<<<<<<", LINE2]

    result = find_td3(texts)

    assert result is not None
    assert result.lines[0] == LINE1


def test_ignores_spaces_case_and_guillemets_from_ocr():
    texts = [
        "p<utoeriksson«anna<maria <<<<<<<<<<<<<<<<<<<",
        "L898902C36 UTO7408122F1204159ZE184226B<<<<<10",
    ]

    result = find_td3(texts)

    assert result is not None
    assert (result.surname, result.given_names) == ("ERIKSSON", "ANNA MARIA")
    assert result.all_checks_pass


def test_drops_a_stray_mark_read_before_the_p():
    # The edge of the page read as an I.
    result = find_td3(["IP<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<", LINE2])

    assert result is not None
    assert result.issuing_country == "UTO"


def test_takes_the_line_that_checks_over_a_stray_line_between():
    texts = [LINE1, "SIGNATURE OF BEARER 0123456789 ABCDEFG", LINE2]

    result = find_td3(texts)

    assert result is not None
    assert result.passport_number == "L898902C3"
    assert result.all_checks_pass


@pytest.mark.parametrize(
    "texts",
    [
        [],
        ["DRIVING LICENCE", "Name: Sara", "Valid until 2030"],
        # Line 1 without line 2.
        [LINE1],
        # A long line with filler but no P< start (a visa or ID card line).
        ["I<UTOD231458907<<<<<<<<<<<<<<<", "7408122F1204159UTO<<<<<<<<<<<6"],
    ],
    ids=["nothing", "no-mrz", "line-1-only", "not-a-passport"],
)
def test_finds_nothing_where_there_is_no_passport_mrz(texts):
    assert find_td3(texts) is None
