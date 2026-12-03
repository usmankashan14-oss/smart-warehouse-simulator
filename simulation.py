"""Smart Warehouse Robot Simulator - engine.

Grid world, time step = 1 s, one cell per step.
Routing: space-time A* with a reservation table, so robots never collide or deadlock:
each robot plans its whole trip (dock -> shelf -> packing station -> own dock) around
the trips already booked by other robots.
"""
from collections import deque
from dataclasses import dataclass, replace
from heapq import heappop, heappush
from itertools import count

import numpy as np
import pandas as pd

STRATEGIES = ("FIFO", "Smart (Shortest Job)")
MAX_ROBOTS = 12


@dataclass(frozen=True)
class Config:
    robots: int = 5
    order_rate: float = 6.0   # orders per minute
    duration: int = 600        # seconds
    stations: int = 3          # packing stations (1-4)
    rack_columns: int = 6      # double-rack columns (4-8)
    pick_time: int = 3
    drop_time: int = 3
    seed: int = 7
    express_share: float = 0.15   # fraction of urgent orders
    battery: int = 300            # cells a full battery can drive
    charge_rate: int = 8          # cells of range regained per second
    low_battery: int = 35         # recharge below this percentage


@dataclass
class Layout:
    width: int
    height: int
    shelves: list
    stations: list
    docks: list


def build_layout(cfg: Config) -> Layout:
    width, height = cfg.rack_columns * 3 + 1, 17
    shelves = [(x, y) for c in range(cfg.rack_columns) for x in (c * 3 + 1, c * 3 + 2)
               for y in [*range(2, 7), *range(8, 13)]]
    stations = [(int((i + 0.5) * width / cfg.stations), 14) for i in range(cfg.stations)]
    # docks are private bays on the bottom row: only their owner may enter them
    docks = [(int((i + 0.5) * width / MAX_ROBOTS), height - 1) for i in range(MAX_ROBOTS)]
    return Layout(width, height, shelves, stations, docks[:cfg.robots])


def pick_cell(shelf):
    """Aisle cell next to a shelf."""
    x, y = shelf
    return (x - 1, y) if x % 3 == 1 else (x + 1, y)


class NoRoute(Exception):
    pass


class Router:
    def __init__(self, layout: Layout):
        self.layout = layout
        self.blocked = set(layout.shelves) | set(layout.docks)
        self.cells, self.edges = set(), set()   # reservations (x, y, t)
        self._dist = {}

    def neighbours(self, cell, own_dock):
        x, y = cell
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < self.layout.width and 0 <= ny < self.layout.height:
                if (nx, ny) not in self.blocked or (nx, ny) == own_dock:
                    yield nx, ny

    def distances(self, goal):
        """True walking distance from every free cell to goal (BFS, cached)."""
        if goal not in self._dist:
            d, queue = {goal: 0}, deque([goal])
            while queue:
                cur = queue.popleft()
                for nxt in self.neighbours(cur, goal):
                    if nxt not in d:
                        d[nxt] = d[cur] + 1
                        queue.append(nxt)
            # docks are not passable, but we may start a trip from one
            for dock in self.layout.docks:
                if dock not in d:
                    near = [d[n] for n in self.neighbours(dock, dock) if n in d]
                    if near:
                        d[dock] = min(near) + 1
            self._dist[goal] = d
        return self._dist[goal]

    def _free(self, cell, t, own_dock):
        return cell == own_dock or (*cell, t) not in self.cells

    def leg(self, start, t0, goal, hold, own_dock):
        """Path [cell at t0, t0+1, ...] that reaches goal and can stay `hold` seconds."""
        h, tie = self.distances(goal), count()
        heap = [(h[start], 0, next(tie), start, t0, None)]
        parent = {}
        while heap:
            _, _, _, cell, t, prev = heappop(heap)
            if (cell, t) in parent:
                continue
            parent[(cell, t)] = prev
            if cell == goal and all(self._free(goal, t + k, own_dock) for k in range(hold + 1)):
                path, node = [], (cell, t)
                while node:
                    path.append(node[0])
                    node = parent[node]
                return path[::-1] + [goal] * hold
            if t - t0 > 300:
                continue
            for nxt in [cell, *self.neighbours(cell, own_dock)]:
                if (nxt, t + 1) in parent or not self._free(nxt, t + 1, own_dock):
                    continue
                if (nxt, cell, t) in self.edges:          # no head-on swapping
                    continue
                heappush(heap, (t + 1 - t0 + h[nxt], h[nxt], next(tie), nxt, t + 1, (cell, t)))
        raise NoRoute

    def book(self, path, t0, own_dock):
        for k, cell in enumerate(path):
            if cell != own_dock:
                self.cells.add((*cell, t0 + k))
            if k:
                self.edges.add((path[k - 1], cell, t0 + k - 1))


def generate_orders(cfg: Config, layout: Layout):
    """Poisson order arrivals for random shelves. Same seed -> same orders."""
    rng = np.random.default_rng(cfg.seed)
    urgent = np.random.default_rng(cfg.seed + 10_000)
    orders = []
    for t, n in enumerate(rng.poisson(cfg.order_rate / 60, cfg.duration)):
        for _ in range(n):
            shelf = layout.shelves[rng.integers(len(layout.shelves))]
            orders.append({"id": len(orders) + 1, "created": t, "shelf": shelf,
                           "express": bool(urgent.random() < cfg.express_share)})
    return orders


def simulate(cfg: Config, strategy: str) -> dict:
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown strategy: {strategy}")
    layout = build_layout(cfg)
    router = Router(layout)
    orders = generate_orders(cfg, layout)
    T, n = cfg.duration, cfg.robots
    pos = [[layout.docks[r]] * T for r in range(n)]
    state = [[0] * T for _ in range(n)]    # 0 idle, 1 to shelf, 2 picking, 3 delivering, 4 dropping, 5 returning, 6 charging
    target = [[0] * T for _ in range(n)]   # order id
    free_at = [0] * n
    charge = [float(cfg.battery)] * n
    batt = [[100] * T for _ in range(n)]
    sessions = [0] * n
    done_by_robot = [0] * n
    pending, events, next_order = [], [], 0
    log = {o["id"]: {"order": o["id"], "express": o["express"], "created": o["created"], "assigned": None,
                     "picked": None, "delivered": None, "robot": None} for o in orders}

    def trip_length(robot, order):
        cell = pick_cell(order["shelf"])
        to_shelf = router.distances(cell)[layout.docks[robot]]
        station = min(layout.stations, key=lambda s: router.distances(s)[cell])
        return to_shelf + router.distances(station)[cell], station

    for t in range(T):
        while next_order < len(orders) and orders[next_order]["created"] <= t:
            pending.append(orders[next_order])
            next_order += 1
        idle = sorted((r for r in range(n) if free_at[r] <= t), key=lambda r: free_at[r])
        while idle and pending:
            if strategy == "FIFO":
                robot, order = idle[0], next((o for o in pending if o["express"]), pending[0])
            else:  # shortest job first; the age bonus stops old orders from starving
                robot, order = min(((r, o) for r in idle for o in pending),
                                   key=lambda p: trip_length(*p)[0] - 0.15 * (t - p[1]["created"])
                                   - 40 * p[1]["express"])
            idle.remove(robot)
            pending.remove(order)
            station = trip_length(robot, order)[1]
            dock, shelf_cell = layout.docks[robot], pick_cell(order["shelf"])

            # Plan the whole trip first, then book it. If a later leg gets boxed in by other
            # bookings, the robot leaves its dock a little later (waiting there is always safe).
            for delay in range(0, 1000, 3):
                full, marks = [dock] * (delay + 1), [1] * delay
                start, now = dock, t + delay
                try:
                    for goal, hold, move_state, hold_state in (
                            (shelf_cell, cfg.pick_time, 1, 2),
                            (station, cfg.drop_time, 3, 4),
                            (dock, 0, 5, 0)):
                        path = router.leg(start, now, goal, hold, dock)
                        marks += [move_state] * (len(path) - 1 - hold) + [hold_state] * hold
                        full += path[1:]
                        start, now = goal, now + len(path) - 1
                    break
                except NoRoute:
                    continue
            router.book(full, t, dock)
            picked = t + marks.index(2) + cfg.pick_time if cfg.pick_time else t + marks.index(3)
            delivered = t + len(marks) - 1 - marks[::-1].index(4) + 1

            for k, cell in enumerate(full[1:], start=1):
                if t + k < T:
                    pos[robot][t + k] = cell
                    state[robot][t + k] = marks[k - 1]
                    target[robot][t + k] = order["id"]
            level = charge[robot]
            for k, cell in enumerate(full[1:], start=1):
                level = max(0.0, level - (cell != full[k - 1]))
                if t + k < T:
                    batt[robot][t + k] = round(level / cfg.battery * 100)
            end = t + len(full)
            # recharge at the dock if low, or if the next long trip might not fit
            if level < max(cfg.battery * cfg.low_battery / 100, 120):
                sessions[robot] += 1
                if end < T:
                    events.append([end, 2, *dock, robot, order["id"]])
                while level < cfg.battery:
                    level = min(cfg.battery, level + cfg.charge_rate)
                    if end < T:
                        state[robot][end] = 6
                        batt[robot][end] = round(level / cfg.battery * 100)
                    end += 1
            charge[robot] = level
            for k in range(end, T):
                batt[robot][k] = round(level / cfg.battery * 100)
            free_at[robot] = end
            row = log[order["id"]]
            row.update(assigned=t, robot=robot + 1)
            if picked < T:
                row["picked"] = picked
                events.append([picked, 0, *order["shelf"], robot, order["id"]])
            if delivered < T:
                row["delivered"] = delivered
                done_by_robot[robot] += 1
                events.append([delivered, 1, *station, robot, order["id"]])

    odf = pd.DataFrame(log.values(), columns=["order", "express", "created", "assigned", "picked", "delivered", "robot"])
    odf = odf.astype({c: "float" for c in ["assigned", "picked", "delivered", "robot"]})
    # unfinished orders count with the time elapsed so far (no survivorship bias)
    odf["delivery_time"] = odf["delivered"].fillna(T) - odf["created"]
    odf["queue_time"] = odf["assigned"].fillna(T) - odf["created"]

    robots, heat = [], np.zeros((layout.height, layout.width))
    for r in range(n):
        busy = sum(1 <= s <= 5 for s in state[r])
        moves, waits = 0, 0
        for t in range(1, T):
            if pos[r][t] != pos[r][t - 1]:
                moves += 1
                x, y = pos[r][t]
                heat[y, x] += 1
            elif state[r][t] in (1, 3, 5):
                waits += 1
        robots.append({"Robot": f"R{r + 1}", "Orders delivered": done_by_robot[r],
                       "Distance (cells)": moves, "Utilization (%)": round(busy / T * 100, 1),
                       "Traffic waits (s)": waits, "Charges": sessions[r],
                       "Charging time (s)": sum(s == 6 for s in state[r]),
                       "Battery at end (%)": batt[r][-1]})
    rdf = pd.DataFrame(robots)

    delivered = int(odf["delivered"].notna().sum())
    times = odf["delivery_time"] if len(odf) else pd.Series([0.0])
    t_axis = np.arange(T)
    created = np.sort(odf["created"].to_numpy(dtype=float))
    finished = np.sort(odf["delivered"].dropna().to_numpy(dtype=float))
    c_now = np.searchsorted(created, t_axis, side="right")
    d_now = np.searchsorted(finished, t_axis, side="right")
    timeline = pd.DataFrame({"time": t_axis, "created": c_now, "delivered": d_now,
                             "backlog": c_now - d_now,
                             "busy_robots": [sum(1 <= state[r][t] <= 5 for r in range(n)) for t in range(T)]})
    metrics = {
        "Orders created": len(odf),
        "Orders delivered": delivered,
        "Open orders": len(odf) - delivered,
        "Avg delivery time (s)": round(float(times.mean()), 1),
        "95th percentile (s)": round(float(times.quantile(0.95)), 1),
        "Max delivery time (s)": round(float(times.max()), 1),
        "Throughput (orders/hour)": round(delivered * 3600 / T),
        "Robot utilization (%)": round(float(rdf["Utilization (%)"].mean()), 1),
        "Total distance (cells)": int(rdf["Distance (cells)"].sum()),
        "Traffic waits (s)": int(rdf["Traffic waits (s)"].sum()),
        "Express avg delivery (s)": round(float(times[odf["express"]].mean()), 1) if odf["express"].any() else 0.0,
        "Charging sessions": int(sum(sessions)),
        "Charging time (s)": int(rdf["Charging time (s)"].sum()),
    }
    return {"layout": layout, "orders": odf, "robots": rdf, "timeline": timeline, "heat": heat,
            "metrics": metrics, "pos": pos, "state": state, "target": target, "events": sorted(events), "battery": batt,
            "express": [o["id"] for o in orders if o["express"]],
            "shelf_of": {o["id"]: o["shelf"] for o in orders}}


def fleet_experiment(cfg: Config, fleet=range(1, MAX_ROBOTS + 1), runs: int = 3) -> pd.DataFrame:
    rows = []
    for robots in fleet:
        for strategy in STRATEGIES:
            m = [simulate(replace(cfg, robots=robots, seed=cfg.seed + k), strategy)["metrics"]
                 for k in range(runs)]
            rows.append({"Robots": robots, "Strategy": strategy,
                         **pd.DataFrame(m).mean().round(1).to_dict()})
    return pd.DataFrame(rows)
