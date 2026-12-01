"""Measure frame times only between two survey markers where the player moved."""
import argparse
import csv
import json
import math
import re
import statistics
from pathlib import Path


def summarize(times):
    positive = sorted(t for t in times if math.isfinite(t) and t > 0)
    if not positive:
        return {"samples": 0}
    return dict(samples=len(positive), mean_ms=round(statistics.mean(positive), 3),
                mean_fps=round(1000/statistics.mean(positive), 2),
                p99_ms=positive[math.ceil(0.99*len(positive))-1], worst_ms=positive[-1])


def report(log, frames, before, after):
    pattern = r'\[survey\] tag=(\S+) status=position frame=(\d+) actor=(0x[0-9a-f]+) xyz=([\d.,-]+)'
    marks = {name: (int(frame), actor, list(map(float, xyz.split(','))))
             for name, frame, actor, xyz in re.findall(pattern, log.read_text())}
    start, end = marks[before], marks[after]
    distance = math.dist(start[2], end[2])
    if end[0] <= start[0] or start[1] != end[1] or distance < 1:
        raise ValueError("Survey must show the same actor moving at least one metre")
    times = {'@frame_ms': [], '@presented_ms': [], '@gpu_ms': []}
    with frames.open() as stream:
        for row in csv.reader(stream, delimiter='\t'):
            if len(row) == 3 and row[1] in times and start[0] <= int(row[0]) < end[0]:
                times[row[1]].append(float(row[2]))
    if len(times['@frame_ms']) != end[0] - start[0]:
        raise ValueError("Incomplete frame sample")
    return dict(markers=[before, after], frames=[start[0], end[0]], distance_m=round(distance, 3),
                timings={metric: summarize(values) for metric, values in times.items()})


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('log', type=Path)
    args.add_argument('frames', type=Path)
    args.add_argument('before')
    args.add_argument('after')
    print(json.dumps(report(**vars(args.parse_args())), indent=2))
