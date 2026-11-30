import unittest
from compiler import parse_program, evaluate_operations_cost, optimize_instructions

class TestCompiler(unittest.TestCase):
    def test_parse(self):
        filename = 'data/program_1.txt'
        instructions = parse_program(filename)
        self.assertEqual(len(instructions), 5)
        self.assertTrue("result" in instructions[-1])


    def test_1(self):
        filename = 'data/program_1.txt'
        instructions = parse_program(filename)
        runtime, memory = evaluate_operations_cost(instructions)
        self.assertEqual(runtime, 17)
        self.assertEqual(memory, 4)


    # UNCOMMENTED (original tests.py lines 20-25)
    def test_2(self):
        filename = 'data/program_2.txt'
        instructions = parse_program(filename)
        runtime, memory = evaluate_operations_cost(instructions)
        self.assertEqual(runtime, 18)
        self.assertEqual(memory, 4)


    # UNCOMMENTED (original tests.py lines 28-34)
    def test_2_opt(self):
        filename = 'data/program_2.txt'
        instructions = parse_program(filename)
        optimized_instructions = optimize_instructions(instructions)
        opt_runtime, opt_memory = evaluate_operations_cost(optimized_instructions)
        self.assertEqual(opt_runtime, 14)
        self.assertEqual(opt_memory, 0)


    # UNCOMMENTED (original tests.py lines 37-43)
    def test_3_opt(self):
        filename = 'data/program_3.txt'
        instructions = parse_program(filename)
        optimized_instructions = optimize_instructions(instructions)
        opt_runtime, opt_memory = evaluate_operations_cost(optimized_instructions)
        self.assertEqual(opt_runtime, 14)
        self.assertEqual(opt_memory, 0)


    # UNCOMMENTED (original tests.py lines 46-52)
    def test_4_opt(self):
        filename = 'data/program_4.txt'
        instructions = parse_program(filename)
        optimized_instructions = optimize_instructions(instructions)
        opt_runtime, opt_memory = evaluate_operations_cost(optimized_instructions)
        self.assertEqual(opt_runtime, 7)
        self.assertEqual(opt_memory, 0)


    # UNCOMMENTED (original tests.py lines 55-61)
    def test_5_opt(self):
        filename = 'data/program_5.txt'
        instructions = parse_program(filename)
        optimized_instructions = optimize_instructions(instructions)
        opt_runtime, opt_memory = evaluate_operations_cost(optimized_instructions)
        self.assertEqual(opt_runtime, 19)
        self.assertEqual(opt_memory, 0)


    # UNCOMMENTED (original tests.py lines 64-70)
    def test_6_opt(self):
        filename = 'data/program_6.txt'
        instructions = parse_program(filename)
        optimized_instructions = optimize_instructions(instructions)
        opt_runtime, opt_memory = evaluate_operations_cost(optimized_instructions)
        self.assertEqual(opt_runtime, 9)
        self.assertEqual(opt_memory, 0)


    # UNCOMMENTED (original tests.py lines 73-79)
    def test_7_opt(self):
        filename = 'data/program_7.txt'
        instructions = parse_program(filename)
        optimized_instructions = optimize_instructions(instructions)
        opt_runtime, opt_memory = evaluate_operations_cost(optimized_instructions)
        self.assertEqual(opt_runtime, 1)
        self.assertEqual(opt_memory, 0)


if __name__ == '__main__':
    unittest.main()

