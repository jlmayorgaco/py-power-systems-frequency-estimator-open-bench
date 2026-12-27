# Third-party notices

The SOGI_PLL estimator in src/openfreqbench/estimators/monophasic/f0_pll/sogi_pll.py adapts the P03 implementation from revision d5abb987b2c3f0710a7efc69a446fa526abdae47. The following notice applies to the adapted component.

MIT License

Copyright (c) 2026 Juan Lugo

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

## Browser laboratory

The source-only archive `web/panel/p03-source.zip` contains 16 fixed P03 estimators, their shared Python modules, settings and the accompanying MIT license. Copyright (c) 2026 Juan Lugo. The [licensed source tree](https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/tree/9ab28b51445a8658b00b5e751ec67cab8fae348b/src/estimators) matches the implementation tree at `1f0a249989574fd7be402192597ed5a9b46ab220`. Run `scripts.pack_panel` against both Git objects to recheck the source and settings. No manuscript, recordings, weights or bytecode are included.

The deployed research workers use the unchanged [Pyodide 0.29.3 distribution and source](https://github.com/pyodide/pyodide/tree/0.29.3) under MPL-2.0, including [CPython](https://docs.python.org/3/license.html), and the [NumPy 2.2.5 wheel](https://github.com/numpy/numpy/blob/v2.2.5/LICENSE.txt) under its accompanying license. The browser build pins the npm package integrity and verifies the wheel SHA-256 before serving local copies.

## CodeMirror 5.65.21

The optional local Studio package uses CodeMirror under the MIT license. The build includes the complete copyright and permission notice from the locked package in the generated study script. See [upstream](https://codemirror.net/5/) and the [dependency lock](lab/studio/package-lock.json).
