# Example project

A minimal roadmap-kit project used by the test suite and by humans who want to
see the board before wiring up their own repo. It exercises every status
(done / in-progress / blocked-with-re-open-condition / ready), a cross-item
dependency, a milestone with a lane default, and one milestone-less item.

Try it:

```bash
python roadmap/check.py --strict --root example
python roadmap/gen.py --root example
python roadmap/serve.py --root example --no-open
```
