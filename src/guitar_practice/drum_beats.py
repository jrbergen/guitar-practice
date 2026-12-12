"""Original drum grooves on straight or triplet grids."""

from dataclasses import dataclass


@dataclass(frozen=True)
class DrumBeat:
    name: str
    meter: str
    subdivisions: int
    steps: int
    hits: tuple[tuple[int, str, str], ...]


def groove(name: str, meter: str = "4/4", subdivisions: int = 4, **lanes: str) -> DrumBeat:
    # X is an accent, x a regular hit, g a ghost note, and . a rest.
    # Whitespace groups pulses. Use | to mark barlines when the meter changes.
    grids = {voice: "".join(grid.split()) for voice, grid in lanes.items()}
    bar_lengths = []
    for signature in meter.split("+"):
        numerator, denominator = map(int, signature.split("/"))
        length, remainder = divmod(numerator * 4 * subdivisions, denominator)
        if remainder:
            raise ValueError(f"Grid cannot represent {signature} in {name}")
        bar_lengths.append(length)
    if len(bar_lengths) > 1:
        if any([len(bar) for bar in grid.split("|")] != bar_lengths for grid in grids.values()):
            raise ValueError(f"Invalid bar lengths for {name}")
        grids = {voice: grid.replace("|", "") for voice, grid in grids.items()}
    steps = len(next(iter(grids.values())))
    if steps % sum(bar_lengths) or any(
        len(grid) != steps or set(grid) - set("Xxg.") for grid in grids.values()
    ):
        raise ValueError(f"Invalid drum grid for {name}")
    hits = tuple(sorted(
        (step, voice, strength)
        for voice, grid in grids.items()
        for step, strength in enumerate(grid)
        if strength != "."
    ))
    return DrumBeat(name, meter, subdivisions, steps, hits)


DRUM_BEATS = {
    "Rock": (
        groove("Straight Backbeat",
               kick="X... .... X.x. ....", snare=".... X... .... X...",
               hat="X.x. X.x. X.x. X.x."),
        groove("Driving Eighths",
               kick="X..x ..x. X... ..x.", snare=".... X... ...g X...",
               hat="X.x. X.x. X.x. X...", open_hat=".... .... .... ..x."),
        groove("Half-Time Stomp",
               kick="X... ..x. .... X..x", snare=".... ...g X... ....",
               ride="X.x. X.x. X.x. X.x.", floor_tom=".... .... .... ..x."),
        groove("Blues Shuffle", "4/4", 3,
               kick="X.. ..x X.. ...", snare="... X.. ..g X..",
               ride="X.x X.x X.x X.x", rim="... ... ... ..g"),
        groove("Arena Fill",
               kick="X... ..x. X..x ....  X... ..x. X... ....",
               snare=".... X... .... X...  .... X... ...g Xx..",
               hat="..x. X.x. X.x. X.x.  X.x. X.x. X.x. ....",
               crash="X... .... .... ....  .... .... .... ....",
               high_tom=".... .... .... ....  .... .... .... ..x.",
               floor_tom=".... .... .... ....  .... .... .... ...X"),
        groove("Rock Waltz", "3/4",
               kick="X... .... ..x.  X... ..x. ....",
               snare=".... X... X...  .... X... X..g",
               hat="X.x. x.x. x.x.  X.x. x.x. x...",
               open_hat=".... .... ....  .... .... ..x."),
        groove("Rolling Rock", "6/8",
               kick="X...x. ......  X..... ....x.",
               snare="...... X...g.  ...... X.....",
               ride="X.x.x. X.x.x.  X.x.x. X.x.x."),
        groove("Five-Beat Riff", "5/4",
               kick="X... ..x. X..x X... ..x.", snare=".... X... .... .... X...",
               hat="X.x. x.x. x.x. X.x. x...", open_hat=".... .... .... .... ..x."),
    ),
    "Punk": (
        groove("Skate Punk",
               kick="X... Xx.. X... Xx..", snare="..X. ..X. ..X. ..X.",
               ride="X.x. X.x. X.x. X.x."),
        groove("Hardcore D-Beat",
               kick="X..x .x.. X..x .x..", snare="..X. ..X. ..X. ..X.",
               ride="..x. X.x. X.x. X.x.", crash="X... .... .... ...."),
        groove("Hardcore Two-Step",
               kick="X..x ..x. X..x ..x.", snare=".... X... .... X...",
               open_hat="X.x. X.x. X.x. X.x."),
        groove("Garage Downstrokes",
               kick="X... .... X.x. ....", snare=".... X... .... X...",
               open_hat="X.x. X.x. X.x. X.x."),
        groove("Punk Breakdown",
               kick="X.x. ...x .... ..x.  X.x. ...x .... .xx.",
               snare=".... .... X... ....  .... .... X... ...x",
               floor_tom="X... .... .... X...  X... .... .... X...",
               ride=".... X.x. X.x. ..x.  X.x. X.x. X.x. ....",
               crash="X... .... .... ....  .... .... .... ...."),
        groove("Hardcore Sprint", "2/4",
               kick="X... X.x.  X.x. X...", snare="..X. ...X  ...X ..X.",
               ride="X.x. X.x.  X.x. X.x."),
        groove("Punk Waltz", "3/4",
               kick="X.x. .... ..x.  X... ..x. ....",
               snare=".... X... X...  .... X... X...",
               hat="X.x. X.x. x.x.  X.x. X.x. x...",
               open_hat=".... .... ....  .... .... ..X."),
        groove("Compound Punk Drive", "6/8",
               kick="X...x. ....x.  X..... ....x.",
               snare="...... X.....  ...... X...x.",
               ride="..x.x. X.x.x.  X.x.x. X.x...",
               crash="X..... ......  ...... ......"),
        groove("Math Punk Cut", "7/8",
               kick="X.x. X... X... ..", snare=".... ..X. ..X. x.",
               hat="X.x. X.x. X.x. ..", open_hat=".... .... .... X."),
    ),
    "Metal": (
        groove("Double-Kick Drive",
               kick="Xxxx xxxx Xxxx xxxx", snare=".... X... .... X...",
               ride="X.x. x.x. X.x. x.x."),
        groove("Gallop",
               kick="X.xx x.xx X.xx x.xx", snare=".... X... .... X...",
               hat="X.x. X.x. X.x. X...", open_hat=".... .... .... ..X."),
        groove("Blast Beat",
               kick="X.x. x.x. X.x. x.x.", snare=".x.X .x.X .x.X .x.X",
               ride="X.x. x.x. X.x. x.x.", bell=".... X... .... X..."),
        groove("Sludge Half-Time",
               kick="X..x ..x. .... X.x.", snare=".... .... X... ...g",
               floor_tom="X... ..x. .... X...", crash="X... .... X... ....",
               ride="..x. X.x. ..x. X.x."),
        groove("Thrash Ride",
               kick="X.x. x... Xxxx x.x.  X.x. x.x. Xxxx x.xx",
               snare=".... X... .... X...  .... X... .... Xxx.",
               bell="X... X... X... X...  X... X... X... X...",
               ride="..x. ..x. ..x. ..x.  ..x. ..x. ..x. ....",
               crash="X... .... .... ....  .... .... .... ....",
               floor_tom=".... .... .... ....  .... .... .... ...X"),
        groove("Compound Double Kick", "6/8",
               kick="X.xx.x x.xx.x", snare="...... X.....",
               bell="X..... X.....", ride="..x.x. ..x.x."),
        groove("Doom Triplets", "12/8",
               kick="X...x. ....x. X.x... ....x.", snare="...... X..... ...... X.....",
               ride="..x.x. X.x.x. X.x.x. X.x.x.", crash="X..... ...... ...... ......",
               floor_tom="...... ...... X..... .....x"),
        groove("Seven-Eighths Chug", "7/8",
               kick="X.xx.x X.xx x.xx", snare="...... ..X. ....",
               bell="X.x.x. X.x. X.x.", floor_tom="...... .... ...x"),
    ),
    "Prog metal": (
        groove("Seven in 2+2+3", "7/8",
               kick="X.x. X... X..x ..", snare=".... ..X. .... X.",
               bell="X.x. X.x. X.x. x.", open_hat=".... .... ...x .."),
        groove("Five-Beat Turnaround", "5/4",
               kick="X..x .... X.x. ..x. X...", snare=".... X... ...g X... ....",
               ride="X.x. x.x. X.x. x.x. X.x.", high_tom=".... .... .... .... ..x.",
               floor_tom=".... .... .... .... ...X"),
        groove("Nine in 2+2+2+3", "9/8",
               kick="X..x X... X.x. X..x ..", snare=".... ..X. .... ..X. .g",
               hat="X.x. X.x. X.x. X.x. x.", bell="X... X... X... X... .."),
        groove("Eleven in 3+3+3+2", "11/8",
               kick="X..x .. X.x. .x X..x .. X...",
               snare=".... X. .... X. .... X. ..X.",
               bell="X.x. x. X.x. x. X.x. x. X.x.",
               floor_tom=".... .. .... .. .... .. ...x"),
        groove("Displaced Accents",
               kick="X..x ..x. .x.. X.x.  X..x ..x. .x.. X..x",
               snare=".... X... ..g. X...  .... X... ...g X...",
               bell="X..x ..X. .x.. X...  X..x ..X. .x.. X...",
               hat="..x. x.x. x.x. x.x.  ..x. x.x. x.x. x...",
               open_hat=".... .... .... ....  .... .... .... ..X."),
        groove("Five in 3+2", "5/8",
               kick="X..x.x X.xx", snare="....g. ..X.",
               ride="X.x.x. X.x.", floor_tom="...... ...x"),
        groove("Thirteen in 3+3+3+4", "13/8",
               kick="X.xx.x X..x.x X.xx.x X...x.xx",
               snare="....g. ..X... ....g. ....X...",
               bell="X.x.x. X.x.x. X.x.x. X.x.x.x.",
               floor_tom="...... ...... ...... .......x"),
        groove("Fifteen in 4+4+4+3", "15/16",
               kick="X..x X.x. X..x X.x", snare=".... X... ..g. X..",
               hat="X.x. ..x. X.x. ..x", bell=".... X... .... X.."),
        groove("Nine in 3+3+3", "9/8",
               kick="X.xx.x ...... X.xxxx", snare="...... X...g. ....g.",
               ride="X.x.x. X.x.x. X.x.x.", high_tom="...... ....x. ......",
               floor_tom="...... ...... .....X"),
        groove("Alternating Chug", "7/8 + 4/4",
               kick="X..x Xx.. X..x .. | X..x ..xx X.x. ...x",
               snare=".... ..X. .... X. | .... X... .... X...",
               bell="..x. X.x. X.x. x. | X.x. X.x. X.x. X.x.",
               crash="X... .... .... .. | X... .... .... ...."),
    ),
    "Pop": (
        groove("Four on the Floor",
               kick="X... X... X... X...", snare=".... X... .... X...",
               hat="x... x... x... x...", open_hat="..x. ..X. ..x. ..X."),
        groove("Syncopated Pop",
               kick="X..x ..x. ..x. ....  X..x ..x. X... ...x",
               rim=".... X... .... X...  .... X... .... ....",
               snare=".... .... ...g ....  .... .... ...g X...",
               hat="X.xx X.x. X.xx X.x.  X.xx X.x. X.xx X...",
               open_hat=".... .... .... ....  .... .... .... ..x."),
        groove("Pop Waltz", "3/4",
               kick="X... ..x. ....  X... .... ..x.",
               snare=".... .... X...  .... .... X...",
               hat="X.x. x.x. x.x.  X.x. x.x. x.x."),
        groove("Six-Eighths Ballad", "6/8",
               kick="X..... ....x.  X...x. ......",
               snare="...... X...g.  ...... X.....",
               hat="X.x.x. X.x.x.  X.x.x. X.x...",
               open_hat="...... ......  ...... ....x."),
    ),
    "Country": (
        groove("Train Beat",
               kick="X... .... X... ....", snare=".gxg Xgxg .gxg Xgxg",
               hat="X.x. X.x. X.x. X.x."),
        groove("Country Shuffle", "4/4", 3,
               kick="X.. ... X.x ...", rim="... X.. ... X..",
               hat="X.x x.x X.x x.x", snare="... ..g ... ..g"),
        groove("Two-Step Train", "2/4",
               kick="X... ....  X... ....", snare=".gxg Xgxg  .gxg Xgxg",
               hat="X... x.x.  X.x. x...", open_hat=".... ....  .... ..x."),
        groove("Country Waltz", "3/4",
               kick="X... .... ....  X... .... ....",
               rim=".... x... X...  .... x... X...",
               hat="X.x. x.x. x.x.  X.x. x.x. x.x.",
               snare=".... .... ....  .... .... ...g"),
        groove("Country Ballad", "6/8",
               kick="X..... ....x.  X..... ......",
               rim="...... X.....  ...... X.....",
               hat="X.x.x. X.x.x.  X.x.x. X.x.x.",
               snare="...... ....g.  ...... ....g."),
    ),
}
