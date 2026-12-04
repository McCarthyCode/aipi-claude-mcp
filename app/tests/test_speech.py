import pytest

from speech import speakable, spoken_clock, spoken_number

CASES = [
    # Decimals, thousands and years are left for the engine, which reads them well.
    ("Pi is about 3.14159.", "Pi is about 3.14159."),
    ("About 1,000 people came in 2026.", "About 1,000 people came in 2026."),
    ("Version 2.0 shipped.", "Version 2.0 shipped."),
    # Negative temperatures.
    ("Lows near -5°C.", "Lows near minus 5 degrees Celsius."),
    ("It was −12 degrees.", "It was minus 12 degrees."),
    ("It's -3°F outside.", "It's minus 3 degrees outside."),
    ("COVID-19 cases fell.", "COVID-19 cases fell."),
    # Temperatures and units.
    ("It's 72°F with 15 mph winds.", "It's 72 degrees with 15 miles per hour winds."),
    ("Highs near 50F.", "Highs near 50 degrees."),
    ("Apt 5F is upstairs.", "Apt 5F is upstairs."),
    ("Floor 5F and 6F.", "Floor 5F and 6F."),
    ("The low is 30°.", "The low is 30 degrees."),
    ("Wind at 20 km/h.", "Wind at 20 kilometers per hour."),
    ("It weighs 1 lb.", "It weighs 1 pound."),
    ("It's 5km away.", "It's 5 kilometers away."),
    ("Walk 3 mi. then rest.", "Walk 3 miles then rest."),
    ("It is 5 ft. Then it ends.", "It is 5 feet. Then it ends."),
    # Percentages.
    ("A 40% chance of rain.", "A 40 percent chance of rain."),
    ("Up 10-20% this year.", "Up 10 to 20 percent this year."),
    ("Less than <5% of them.", "Less than less than 5 percent of them."),
    # Ranges, and things that only look like ranges.
    ("Highs 48-56 today.", "Highs 48 to 56 today."),
    ("Highs 48–56 today.", "Highs 48 to 56 today."),
    ("From 1990-1995.", "From 1990 to 1995."),
    ("Between 1.5-2.5 inches.", "Between 1.5 to 2.5 inches."),
    ("The score was 3-2.", "The score was 3-2."),
    ("Open December 4-6.", "Open December 4 to 6."),
    ("Temps -5-10 today.", "Temps minus 5 to 10 today."),
    ("Lows -10 to -5.", "Lows minus 10 to minus 5."),
    # Subtraction is not a range.
    ("So 10 - 3 is 7.", "So 10 minus 3 is 7."),
    ("Subtract: 10-4 leaves 6.", "Subtract: 10 minus 4 leaves 6."),
    ("So 5-3=2.", "So 5 minus 3 equals 2."),
    ("And 3-5 = -2.", "And 3 minus 5 equals minus 2."),
    ("Then -2 - 3 is -5.", "Then minus 2 minus 3 is minus 5."),
    ("Then -2 - 3.", "Then minus 2 minus 3."),
    ("It went 10 - 3.", "It went 10 - 3."),
    # Model numbers are names, not ranges.
    ("A Boeing 737-800 landed.", "A Boeing 737-800 landed."),
    ("Boeing 737-800.", "Boeing 737-800."),
    ("Boeing 737-800 jets landed.", "Boeing 737-800 jets landed."),
    # "is" after a range is not a result unless a number follows.
    ("The range 48-56 is typical.", "The range 48 to 56 is typical."),
    ("A 9-5 is hard work.", "A 9-5 is hard work."),  # left >= right: left alone, like a score
    ("The low is -3 - -1.", "The low is minus 3 to minus 1."),
    ("So 3x4=12.", "So 3 times 4 equals 12."),
    ("Call 555-1234 or 1-800-555-1234.", "Call 555-1234 or 1-800-555-1234."),
    ("Due 12-04-2026.", "Due 12-04-2026."),
    ("So 5 - 3 = 2.", "So 5 minus 3 equals 2."),
    ("Open Monday–Friday.", "Open Monday to Friday."),
    # Times.
    ("The meeting is at 3:05 PM. Then lunch.", "The meeting is at 3:05 p m. Then lunch."),
    ("Lunch at 12pm, bed at 12 a.m.", "Lunch at noon, bed at midnight."),
    ("Open 9am-5pm.", "Open 9 a m to 5 p m."),
    ("I'll be there at 3 p.m. Then we leave.", "I'll be there at 3 p m. Then we leave."),
    ("Wake at 7 AM tomorrow.", "Wake at 7 a m tomorrow."),
    ("It's 15:05 now.", "It's 15:05 now."),
    ("I am 5 am I not?", "I am 5 a m I not?"),
    ("Book 10 a meeting.", "Book 10 a meeting."),
    # Dates and ordinals.
    ("It's on 2026-12-03.", "It's on Thursday, December 3, 2026."),
    ("Dec. 4 is close.", "December 4 is close."),
    ("Sept 9 and May 5.", "September 9 and May 5."),
    ("The 4th of July, the 21st century and the 1990s.", "The 4th of July, the 21st century and the 1990s."),
    ("Born in 1867, died 1934.", "Born in 1867, died 1934."),
    # Abbreviations.
    ("Chicago, IL is cold.", "Chicago, Illinois is cold."),
    ("In St. Louis, MO.", "In St. Louis, Missouri."),
    ("Portland, OR and Seattle, WA.", "Portland, Oregon and Seattle, Washington."),
    ("Washington, DC.", "Washington, D C."),
    ("Hello, OK let's go.", "Hello, OK let's go."),
    ("Jane Doe, MD, is a surgeon.", "Jane Doe, MD, is a surgeon."),
    ("Ask John Smith, PA.", "Ask John Smith, PA."),
    ("Send it to Baltimore, MD 21201.", "Send it to Baltimore, Maryland 21201."),
    ("Fruit, e.g. apples, etc.", "Fruit, for example apples, and so on."),
    ("Pears, etc. are fine.", "Pears, and so on are fine."),
    ("Cats vs. dogs.", "Cats versus dogs."),
    ("Status: N/A.", "Status: not available."),
    ("Climb Mt. Everest.", "Climb Mount Everest."),
    ("The U.S. economy.", "The U.S. economy."),
    # Symbols.
    ("Salt & pepper.", "Salt and pepper."),
    ("AT&T and C++ and C#.", "AT and T and C plus plus and C sharp."),
    ("So 2 + 2 = 4.", "So 2 plus 2 equals 4."),
    ("About ~10 people.", "About about 10 people."),
    ("Answer yes/no.", "Answer yes or no."),
    ("He/she can and/or will.", "He or she can and or will."),
    ("It costs $5/month.", "It costs 5 dollars per month."),
    ("Speeds in miles/hour.", "Speeds in miles per hour."),
    ("Uses TCP/IP and I/O.", "Uses TCP IP and I O."),
    ("Half is 1/2 and the date 12/4.", "Half is 1/2 and the date 12/4."),
    ("Open 24/7.", "Open 24 7."),
    ("It's 2x faster on a 3 x 4 grid.", "It's 2 times faster on a 3 times 4 grid."),
    ("A 4x4 truck at 1920x1080.", "A 4 by 4 truck at 1920 by 1080."),
    ("He's 5'10\" tall.", "He's 5 feet 10 tall."),
    ("Ranked #1.", "Ranked number 1."),
    # Money.
    ("It's $1.50 or $0.99.", "It's 1 dollar and 50 cents or 99 cents."),
    ("Worth $2.5 billion, or $50k.", "Worth 2.5 billion dollars, or 50 thousand dollars."),
    ("It's $1,000.", "It's 1,000 dollars."),
    # URLs.
    ("See https://www.irs.gov/filing/individuals for details.", "See irs.gov for details."),
    ("Go to www.weather.gov.", "Go to weather.gov."),
    ("Read [the guide](https://example.com/a_(b)) now.", "Read the guide now."),
    # Markdown, citations and brackets.
    ("**Paris** is the *capital* of `France`.", "Paris is the capital of France."),
    ("Paris is the capital [1][2].", "Paris is the capital."),
    ("Paris is the capital.[^3]", "Paris is the capital."),
    ("Paris (the capital) is big.", "Paris, the capital, is big."),
    ("It's [roughly] right.", "It's roughly right."),
    ("## Summary\n- First item\n- Second item\n\nDone", "Summary. First item. Second item. Done."),
    ("Steps:\n1. Mix\n2) Bake", "Steps. Mix. Bake."),
    ("> Quoted text\nhere", "Quoted text here."),
    ("A soft\nwrap.", "A soft wrap."),
    ("```\ncode\n```", "code."),
    ("| Day | High |\n|---|---|\n| Mon | 50 |", "Day, High. Mon, 50."),
    ("Answer.\n\nSources:\n- [A](https://a.com)\n- [B](https://b.com)", "Answer."),
    ("Answer.\nSources: https://a.com", "Answer."),
    ("Sources say www.example.com is down.", "Sources say example.com is down."),
    ("Answer.\n\n**Sources**\n- https://a.com", "Answer."),
    ("Fish &amp; chips<br>today", "Fish and chips today."),
    # Spacing, whitespace and punctuation.
    ("It took 5minutes.End of story.", "It took 5 minutes. End of story."),
    ("The 49ers and the 76ers.", "The 49ers and the 76ers."),
    ("Wow!Really?Yes", "Wow! Really? Yes."),
    ("One,two", "One, two."),
    ("  lots   of\tspace  ", "lots of space."),
    ("Wait... what?!", "Wait, what?"),
    ("Hot — very hot.", "Hot, very hot."),
    ("Nice 🎉 day ✅", "Nice day."),
    ("Visit Zürich, São Paulo and Kraków.", "Visit Zurich, Sao Paulo and Krakow."),
    ("Then; again", "Then. Again."),
]


@pytest.mark.parametrize(("text", "spoken"), CASES)
def test_speakable(text: str, spoken: str) -> None:
    assert speakable(text) == spoken


@pytest.mark.parametrize(("text", "spoken"), CASES)
def test_speakable_is_idempotent(text: str, spoken: str) -> None:
    assert speakable(spoken) == spoken


def test_empty() -> None:
    assert speakable("") == ""
    assert speakable("  \n ") == ""


def test_long_sentence_splits_at_but() -> None:
    text = (
        "The museum opens early on most weekdays during the summer season this year, "
        "but it closes at noon on public holidays and during special private events."
    )
    assert speakable(text) == (
        "The museum opens early on most weekdays during the summer season this year. "
        "But it closes at noon on public holidays and during special private events."
    )


def test_short_list_with_and_is_not_split() -> None:
    text = "Bring flour, sugar, eggs, butter, milk, vanilla, baking powder, and a pinch of salt."
    assert speakable(text) == text


@pytest.mark.parametrize(
    ("hour", "minute", "spoken"),
    [
        (15, 5, "3:05 p m"),
        (9, 0, "9 a m"),
        (0, 0, "midnight"),
        (12, 0, "noon"),
        (12, 30, "12:30 p m"),
        (0, 7, "12:07 a m"),
    ],
)
def test_spoken_clock(hour: int, minute: int, spoken: str) -> None:
    assert spoken_clock(hour, minute) == spoken


@pytest.mark.parametrize(("value", "spoken"), [(-5.4, "minus 5"), (0.4, "0"), (-0.4, "0"), (72.6, "73")])
def test_spoken_number(value: float, spoken: str) -> None:
    assert spoken_number(value) == spoken
