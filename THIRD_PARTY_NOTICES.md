# Third-party notices

CarePath anatomy asset attribution

BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International.
License: https://creativecommons.org/licenses/by/4.0/
Official license (updated 2025-02-27): https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html
Original dataset: BodyParts3D 4.0, isa_BP3D_4.0_obj_99.zip
https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html

Redistribution source: https://github.com/ashemag/human-atlas
Revision: 1c38bf35c254a891200d3cedecfd57abebe83d8d
Original attribution: https://github.com/ashemag/human-atlas/blob/1c38bf35c254a891200d3cedecfd57abebe83d8d/public/ATTRIBUTION.md
Specific source files: public/models/atlas.json and public/models/body-10.bin
Only structure FJ2810 / FMA7163, Skin, is reused. No other meshes or Human Atlas application code are included.

Upstream adaptations: axis/units conversion to meters/Y-up, translation, meshoptimizer simplification with a 0.2% relative error limit.
CarePath adaptations: extracted skin positions (22,902 vertices) and uint32 triangle indices (44,744 triangles), omitted upstream packed normals, recomputed normals in the browser, and applied approximate broad-region vertex colors. This is a reference body, not patient-specific anatomy or a diagnostic model.
Packed file: 274,824 bytes of little-endian float32 XYZ followed by 536,928 bytes of little-endian uint32 indices; total 811,752 bytes.
SHA-256: 7cab9caf7c07e05bb6b2760d9e13dff16496a5c3fc65d142b964b855c6e09f29

Human Atlas application code is MIT, but none was copied. The geometry is separately CC BY 4.0 as above.
Three.js and OrbitControls are used as npm dependencies under the MIT license; their package retains LICENSE. CarePath's renderer and SVG fallback are original implementations.

Three.js / OrbitControls license notice

The MIT License

Copyright © 2010-2026 three.js authors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
THE SOFTWARE.
