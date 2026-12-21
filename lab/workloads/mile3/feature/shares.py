def divide(total, weights):
    """Return a dict allocating total units among all IDs, including zeros.

    total is a nonnegative integer. weights yields (ID, weight) once.
    IDs must be unique strings, weights nonnegative integers (not bool),
    and at least one weight positive. Raise ValueError for invalid weights
    or IDs. Each input item is guaranteed to be a pair.

    Give each ID the floor of total * weight / sum of weights. Allocate
    remaining units one per ID in descending order of fractional remainder,
    breaking ties by ascending ID (Python string order). Use exact arithmetic:
    numbers can be large. Do not iterate once per unit of total.
    """
    raise NotImplementedError
