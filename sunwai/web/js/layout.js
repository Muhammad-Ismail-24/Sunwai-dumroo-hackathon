// Where everything stands on the map. One unit is one pixel, so text keeps its size.

const SKILLS = ["read", "prioritise", "resolve"];
export const RING = 32;
export const SLIP = { width: 82, height: 58 };
const WIDE_FROM = 860;
const WIDE_LEAST = 1040; // Below this the wide map shrinks a little instead of overlapping.
const DESK = 200;
const CORRIDOR = 43; // The height at which long lines pass over Prioritise.

// Left to right, for a normal screen.
function wide(width) {
  const height = 320;
  const box = (x, boxWidth) => ({ x, y: 6, width: boxWidth, height: height - 12 });
  const tray = box(8, 150);
  const human = box(Math.round(width * 0.8), Math.round(width * 0.2) - 8);
  const gap = (human.x - tray.x - tray.width - 3 * DESK) / 4;
  const stations = {};
  SKILLS.forEach((skill, index) => {
    const desk = box(Math.round(tray.x + tray.width + gap + index * (DESK + gap)), DESK);
    const x = desk.x + DESK / 2;
    stations[skill] = { desk, spot: (place, count) => ({ x, y: count === 1 ? 170 : 103 + (place * 134) / (count - 1) }) };
  });
  return {
    width, height, isWide: true, stations, human, slipScale: 1,
    tray: { desk: tray, titleLeft: tray.x + 12, x: tray.x + tray.width / 2, bottom: 262, step: 3.1, count: { x: tray.x + tray.width / 2, y: 292, anchor: "middle" } },
    from: (spot) => ({ x: spot.x + RING + 8, y: spot.y }),
    to: (spot) => ({ x: spot.x - RING - 8, y: spot.y }),
    trayExit: { x: tray.x + tray.width + 2, y: 170 },
    bend: (a, b) => [{ x: (a.x + b.x) / 2, y: a.y }, { x: (a.x + b.x) / 2, y: b.y }],
    // From a Reader to a Resolver: over the top of Prioritise, so that no line runs through an agent.
    farPath: (a, b) => {
      const [first, second] = [stations.prioritise.desk.x - gap / 2, stations.resolve.desk.x - gap / 2];
      return `M${a.x} ${a.y}C${first} ${a.y} ${first} ${CORRIDOR} ${first + 45} ${CORRIDOR}H${second - 45}`
        + `C${second} ${CORRIDOR} ${second} ${b.y} ${b.x} ${b.y}`;
    },
  };
}

// Top to bottom, for a phone.
function tall(width) {
  const box = (y, height) => ({ x: 6, y, width: width - 12, height });
  const stations = {};
  SKILLS.forEach((skill, row) => {
    const desk = box(120 + row * 184, 176);
    const spot = (place, count) => ({ x: Math.round(width * (count === 1 ? 0.55 : 0.32 + (place * 0.44) / (count - 1))), y: desk.y + 96 });
    stations[skill] = { desk, spot };
  });
  return {
    width, height: 988, isWide: false, stations, human: box(672, 310), slipScale: 0.75,
    tray: { desk: box(6, 106), titleLeft: 122, x: 62, bottom: 104, step: 1, count: { x: 122, y: 54, anchor: "start" } },
    from: (spot) => ({ x: spot.x, y: spot.y + 70 }),
    to: (spot) => ({ x: spot.x, y: spot.y - 60 }),
    trayExit: { x: 62, y: 108 },
    bend: (a, b) => [{ x: a.x, y: (a.y + b.y) / 2 }, { x: b.x, y: (a.y + b.y) / 2 }],
    // From a Reader to a Resolver: down the middle, between the two Prioritisers.
    farPath: (a, b) => {
      const middle = Math.round(width * 0.54);
      const [top, bottom] = [stations.prioritise.desk.y + 40, stations.resolve.desk.y];
      return `M${a.x} ${a.y}C${a.x} ${top - 30} ${middle} ${top - 30} ${middle} ${top}V${bottom - 20}`
        + `C${middle} ${bottom + 20} ${b.x} ${bottom} ${b.x} ${b.y}`;
    },
  };
}

export function makeLayout(width) {
  return width >= WIDE_FROM ? wide(Math.max(width, WIDE_LEAST)) : tall(width);
}

// Where a slip rests while an agent holds it.
export function dock(spot, scale) {
  return { x: spot.x - RING - 9 - (SLIP.width / 2) * scale, y: spot.y };
}

// A point on the curve between a and b. `bend` holds its two control points.
export function curvePoint(a, [c, d], b, t) {
  const u = 1 - t;
  const mix = (axis) => u ** 3 * a[axis] + 3 * u * u * t * c[axis] + 3 * u * t * t * d[axis] + t ** 3 * b[axis];
  return { x: mix("x"), y: mix("y") };
}

export function curvePath(a, [c, d], b) {
  return `M${a.x} ${a.y}C${c.x} ${c.y} ${d.x} ${d.y} ${b.x} ${b.y}`;
}
