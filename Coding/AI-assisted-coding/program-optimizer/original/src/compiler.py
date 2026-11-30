def parse_program(file_name):
    """
    Reads a file and returns a list of operation strings (one per line, stripped).
    """
    with open(file_name) as f:
        return [line.strip() for line in f if line.strip()]


def evaluate_operations_cost(operations):
    """
    Computes the total cost of a program given a list of operation strings
    Args:
        operations (list[str]): List of operation strings.
    Returns:
        int: Total cost of all operations.
        int: Total memory cost (temporary variables)
    """
    # TODO implement this function
    return 0, 0


def optimize_instructions(instructions):
    """
    Optimizes instruction set in terms of memory and runtime
    Args:
        operations (list[str]): List of operation strings.
    Returns:
        list[str]: Optimized set of instructions
    """
    # TODO implement this function
    return instructions
