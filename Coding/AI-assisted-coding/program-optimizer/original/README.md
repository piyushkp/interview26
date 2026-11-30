# Program Optimizer: Reconstructed Starter

The original README contents are not shown. The task below is transcribed from
the screenshots' Instructions panel.

## First Part

We need to write a tool that reads a set of instructions from text files and
estimates the runtime and memory costs. Programs are composed of:

- Basic operations with different runtime costs
- Input variables
- Intermediary variables used to store results
- Final variable where result should be included

Please write the function that estimates the runtime and memory costs so that
test_1 and test_2 pass.

## Second Part

Now we need to optimize the programs above to reduce their memory and runtime
estimates. Implement the function that returns a new, equivalent program, that
minimizes the number of operations and variables used. There are additional
tests to check each program.

## Running the starter

Run from this directory so the original relative data paths resolve:

```sh
python3 src/tests.py
```

The parser test should pass. The cost test should fail until its TODO is
implemented. Later tests are commented out, as shown in the screenshots.

## Reconstruction limits

- The cost estimator and optimizer intentionally retain their starter TODOs.
- Operation weights, assignment costs, and full numeric semantics are not shown.
- Source line positions are preserved for the visible compiler and test code;
  soft-wrapped editor lines are represented as single source lines.
- The unseen entry point, dependency list, and notes are marked placeholders.
- The unseen `.cpad` configuration is an empty placeholder.
- This README is reconstructed documentation, not the unseen original README.
