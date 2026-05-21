"""Vehicle recognition service components."""

import os

# Defense-in-depth: Ensure single-threaded CPU calculation environment variables
# are set before native libraries are imported by individual tools or scripts.
thread_env_vars = {
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "VECLIB_MAXIMUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "KMP_DUPLICATE_LIB_OK": "TRUE"
}

for var, val in thread_env_vars.items():
    if var not in os.environ:
        os.environ[var] = val

