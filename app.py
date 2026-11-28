"""CGYRO native desktop application entry point."""
import os
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('MKL_NUM_THREADS', '1')
os.environ.setdefault('MPLBACKEND', 'Agg')

if __name__ == '__main__':
    from updates import launch_active
    launch_active()
    from desktop import main
    main()
