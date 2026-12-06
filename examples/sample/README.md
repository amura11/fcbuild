# fcbuild example

`cad/enclosure.FCStd` is a small model: a spreadsheet alias (`Spreadsheet.Width`), a VarSet
(`Params.WallThickness`) and two boxes (`Body`, `Lid`) driven by them.

```bash
fcbuild inspect cad/enclosure.FCStd   # the names the config can use
fcbuild verify                        # check fcbuild.yaml against the model
fcbuild build                         # 3 variants x 2 objects x 3 formats
```

To use this as the start of your own repo, copy the folder, then add CI with
`fcbuild init --ci github`.
