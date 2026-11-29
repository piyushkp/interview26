# NEW FILE: not in the original. Tests the solution-only brute force and scale.
"""Solution-only checks: the critical-path schedule against the brute force, adversarial cases, and scale."""

import os
import sys

# NEW: lets this file run directly (python3 test_x.py); run.sh's PYTHONPATH still takes priority.
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "solution", "src"))
# NEW: copy snapshots tasks so a test can prove planning leaves them unchanged.
import copy
import math
import random
import time
import unittest

from optimizer import Optimizer
from scheduler import Scheduler
from task import Task, get_critical_path_tasks, get_large_tasks, get_test_tasks
from test_optimizer import assert_valid_schedule


def random_build(rng: random.Random, size: int) -> list:
    tasks = []
    for i in range(size):  # only depend on earlier tasks, so there is never a cycle
        deps = [f"t{j}" for j in range(i) if rng.random() < 0.3]
        tasks.append(Task(f"t{i}", rng.randint(0, 9), deps))
    rng.shuffle(tasks)
    return tasks


class SolutionOnlyTest(unittest.TestCase):
    def test_critical_path_vs_brute_force(self) -> None:  # X1
        rng = random.Random(5)
        matches = trials = 0
        for _ in range(300):
            scheduler = Scheduler(random_build(rng, rng.randint(1, 7)))
            workers = rng.randint(1, 3)
            fast_total, fast = Optimizer(scheduler).parallel_schedule(workers)
            best_total, best = Optimizer(scheduler).parallel_schedule_brute_force(workers)
            assert_valid_schedule(self, scheduler, workers, fast_total, fast)
            assert_valid_schedule(self, scheduler, workers, best_total, best)
            self.assertLessEqual(best_total, fast_total)  # the brute force is the best list schedule
            self.assertLessEqual(fast_total, (2 - 1 / workers) * best_total)  # Graham's list-scheduling bound
            work = sum(t.duration for t in scheduler.get_all_tasks())
            self.assertGreaterEqual(best_total, math.ceil(work / workers))  # no schedule beats this
            trials += 1
            matches += fast_total == best_total
        self.assertGreater(matches / trials, 0.9)  # measured 293 of 300: the heuristic is almost always best

    def test_brute_force_edge_cases(self) -> None:  # X2
        self.assertEqual(Optimizer(Scheduler(get_critical_path_tasks())).parallel_schedule_brute_force(2)[0], 26)
        self.assertEqual(Optimizer(Scheduler(get_test_tasks())).parallel_schedule_brute_force(2)[0], 8)
        self.assertEqual(Optimizer(Scheduler([])).parallel_schedule_brute_force(2), (0, {}))
        with self.assertRaises(ValueError):
            Optimizer(Scheduler(get_test_tasks())).parallel_schedule_brute_force(0)

    def test_scale_3000_tasks(self) -> None:  # X3
        rng = random.Random(9)
        tasks = []
        for i in range(3000):
            deps = [f"t{j}" for j in rng.sample(range(i), min(i, rng.randint(0, 4)))]
            tasks.append(Task(f"t{i}", rng.randint(1, 20), deps))
        scheduler = Scheduler(tasks)
        start = time.time()
        total, timeline = Optimizer(scheduler).parallel_schedule(8)
        elapsed = time.time() - start
        self.assertEqual(len(timeline), 3000)
        completion = {name: end for name, (_, end) in timeline.items()}
        for name, (begin, _) in timeline.items():
            self.assertGreaterEqual(begin, scheduler.earliest_start(name, completion))
        self.assertLess(elapsed, 1.0, f"took {elapsed:.2f}s")

    # NEW: a dependency listed twice is one link, and zero-minute tasks take no time but still gate dependents.
    def test_duplicate_dependencies_and_zero_minute_tasks(self) -> None:  # X4
        scheduler = Scheduler([Task("a", 3, []), Task("b", 2, ["a", "a"]), Task("z", 0, []), Task("y", 0, ["z"]),
                               Task("c", 4, ["y", "b"])])
        self.assertEqual(sorted(Optimizer(scheduler).compute_execution_order()), ["a", "b", "c", "y", "z"])
        for workers in (1, 2):
            optimizer = Optimizer(scheduler)
            for plan in (optimizer.parallel_schedule, optimizer.parallel_schedule_brute_force):
                total, timeline = plan(workers)
                assert_valid_schedule(self, scheduler, workers, total, timeline)
                self.assertEqual(total, 9)  # a -> b -> c; the zero-minute chain adds nothing
        all_zero = Scheduler([Task("p", 0, []), Task("q", 0, ["p", "p"])])
        self.assertEqual(Optimizer(all_zero).parallel_schedule(1), (0, {"p": (0, 0), "q": (0, 0)}))

    # NEW: with more workers than tasks nobody waits for a worker, so each task starts the moment its last
    # dependency ends and the total is the longest chain.
    def test_more_workers_than_tasks_runs_the_longest_chain(self) -> None:  # X5
        tasks = random_build(random.Random(11), 60)
        chain = {}
        for t in sorted(tasks, key=lambda t: int(t.name[1:])):  # t_i only depends on earlier t_j
            chain[t.name] = t.duration + max((chain[dep] for dep in t.depends_on), default=0)
        builds = ((get_test_tasks(), 8), (get_large_tasks(), 26), (get_critical_path_tasks(), 26),
                  (tasks, max(chain.values())))
        for build, longest in builds:
            scheduler = Scheduler(build)
            total, timeline = Optimizer(scheduler).parallel_schedule(len(build) + 1)
            completion = {name: end for name, (_, end) in timeline.items()}
            for name, (start, _) in timeline.items():
                self.assertEqual(start, scheduler.earliest_start(name, completion), name)
            self.assertEqual(total, longest)

    # NEW: planning twice gives the same plan, input order doesn't change totals, and the tasks are untouched.
    def test_repeat_calls_input_order_and_no_mutation(self) -> None:  # X6
        rng = random.Random(3)
        for build, workers, expected in ((get_test_tasks, 2, 8), (get_large_tasks, 3, 26),
                                         (get_critical_path_tasks, 2, 26)):
            tasks = build()
            optimizer = Optimizer(Scheduler(tasks))
            first = optimizer.parallel_schedule(workers)
            order = optimizer.compute_execution_order()
            self.assertEqual(optimizer.parallel_schedule(workers), first)
            self.assertEqual(optimizer.compute_execution_order(), order)  # replaced, not appended to
            self.assertEqual(tasks, build())  # no task or dependency list was edited
            for _ in range(20):
                shuffled = build()
                rng.shuffle(shuffled)
                self.assertEqual(Optimizer(Scheduler(shuffled)).parallel_schedule(workers)[0], expected)
        for _ in range(30):  # the brute force is the best over every order, so input order can't change it
            tasks = random_build(rng, 6)
            snapshot = copy.deepcopy(tasks)
            shuffled = tasks[:]
            rng.shuffle(shuffled)
            self.assertEqual(Optimizer(Scheduler(tasks)).parallel_schedule_brute_force(2)[0],
                             Optimizer(Scheduler(shuffled)).parallel_schedule_brute_force(2)[0])
            self.assertEqual(tasks, snapshot)

    # NEW: 100,000 random tasks on 8 workers, plus a 100,000-task chain that would break a recursive solution.
    def test_scale_100k_tasks(self) -> None:  # X7
        rng = random.Random(9)
        tasks, chain = [], {}
        for i in range(100_000):
            deps = [f"t{j}" for j in rng.sample(range(i), min(i, rng.randint(0, 4)))]
            tasks.append(Task(f"t{i}", rng.randint(1, 20), deps))
            chain[f"t{i}"] = tasks[-1].duration + max((chain[dep] for dep in deps), default=0)
        scheduler = Scheduler(tasks)
        start = time.time()
        total, timeline = Optimizer(scheduler).parallel_schedule(8)
        elapsed = time.time() - start
        self.assertLess(elapsed, 5.0, f"took {elapsed:.2f}s")  # measured 0.7 s
        self.assertEqual(len(timeline), 100_000)
        completion = {name: end for name, (_, end) in timeline.items()}
        for name, (begin, end) in timeline.items():
            self.assertEqual(end - begin, scheduler.get_task(name).duration)
            self.assertGreaterEqual(begin, scheduler.earliest_start(name, completion))
        busy = 0
        events = [(begin, 1) for begin, _ in timeline.values()] + [(end, -1) for _, end in timeline.values()]
        for _, change in sorted(events):
            busy += change  # at equal times a finish (-1) sorts before a start (+1)
            self.assertLessEqual(busy, 8)
        work = sum(t.duration for t in tasks)
        self.assertEqual(total, max(completion.values()))
        self.assertGreaterEqual(total, max(max(chain.values()), math.ceil(work / 8)))
        line = [Task(f"c{i}", 1, [f"c{i - 1}"] if i else []) for i in range(100_000)]
        self.assertEqual(Optimizer(Scheduler(line)).parallel_schedule(4)[0], 100_000)


if __name__ == "__main__":
    unittest.main()
