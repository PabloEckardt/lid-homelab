# Config specs

Design: `config-design.md`. Code: `lid_homelab/config.py`, `lid_homelab/cli.py`, `bin/lid-homelab`. Tests: `tests/test_config.py`.

## Contents

- [x] **CONFIG-001**: When a config file is valid, the config loader shall return the value of every key in the design's key table, using the table's default for each optional key the file leaves out.
- [x] **CONFIG-002**: If a config file lacks `format`, `owner.name` or `owner.account`, then the config loader shall refuse the file and name each missing key.
- [x] **CONFIG-003**: If a config file holds a key or table that is not in the design's key table, at any level, a quoted key such as `"owner.name"` outside its table included, then the config loader shall refuse the file and name it.
- [x] **CONFIG-004**: If a config file's `format` is present and is not the whole number 1, then the config loader shall refuse the file and report that as the only problem.
- [x] **CONFIG-005**: If `owner.account`, `agent.account` or `reader.account` is not a string made of a lower-case letter or underscore followed by at most 31 lower-case letters, digits, underscores or hyphens, or is `root`, then the config loader shall refuse the file and name the key.
- [x] **CONFIG-006**: If any two of the owner's, the agent and the reader's account, defaults included, are the same, then the config loader shall refuse the file.
- [x] **CONFIG-007**: If a value under `paths` is not a string holding an absolute path at least two folders deep with no `.` or `..` segment, doubled slash, trailing slash or control character, then the config loader shall refuse the file and name the key.
- [x] **CONFIG-008**: If any two of the lab path, the work path, the state path (defaults included) and the folder `/etc/lid-homelab` are the same, or one lies inside the other, then the config loader shall refuse the file and name both.
- [x] **CONFIG-009**: If `page.port` is not a whole number from 1024 to 65535, then the config loader shall refuse the file and name the key.
- [x] **CONFIG-010**: If `owner.name` is not a string of 1 to 100 characters, is blank, or holds a control character, then the config loader shall refuse the file and name the key.
- [x] **CONFIG-011**: When a config file with `format` 1 has several problems, the config loader shall report all of them together.
- [x] **CONFIG-012**: If a config file is not valid UTF-8 or not valid TOML, then the config loader shall refuse the file and say so, a number too long for Python to read included.

- [x] **CONFIG-013**: If `reader.model` is not a string of 1 to 100 letters, digits, dots, hyphens, underscores, colons, slashes, `@` or square brackets that starts with a letter or digit, then the config loader shall refuse the file and name the key.

- [x] **CONFIG-040**: When a config file names repos, the config loader shall give for each its path and its lists of paths, and for `lab` the path of `paths.lab`; a list that is not given shall be empty.
- [x] **CONFIG-041**: If a repo's name is not 1 to 50 lower-case letters, digits and hyphens starting with a letter or digit, one other than `lab` has no path, `lab` has one, or a repo has a key that the design's table does not know, then the config loader shall refuse the file and name the repo.
- [x] **CONFIG-042**: If a repo's path breaks the rules for paths, or is the same as, lies in or holds the path of another repo, the lab, the work or the state path or `/etc/lid-homelab`, then the config loader shall refuse the file and name both.
- [x] **CONFIG-043**: If a list of paths of a repo holds something else than a path as a card's scope takes it, then the config loader shall refuse the file and name the list.
- [x] **CONFIG-044**: If a model under `models`, `offered` included, is not a name as CONFIG-013 takes it for the reader, then the config loader shall refuse the file and name the key.

- [x] **CONFIG-050**: When a config file names machines, the config loader shall give the key of each by its name; `main`, which is always there, shall not be among them.
- [x] **CONFIG-051**: If a machine is called `main` or something that is no name by CONFIG-041, has no key, has a key that is not `ssh-ed25519 ` and the 68 characters of an Ed25519 public key, or has a key of the table that the design does not know, then the config loader shall refuse the file and name the machine.
- [x] **CONFIG-052**: If two machines have the same ssh key, then the config loader shall refuse the file and name both.
- [x] **CONFIG-053**: When a config file has a table `main`, the config loader shall give the values of the design's table for another machine's file, with its defaults, and a program that asks shall be told that this is another machine.
- [x] **CONFIG-054**: If a config file with a table `main` lacks `main.address`, `main.host_key` or `main.calls_this`, then the config loader shall refuse it and name each missing key.
- [x] **CONFIG-055**: If a config file with a table `main` has any key but `format`, those of `owner`, `agent.account`, `paths.work` and those of `main`, then the config loader shall refuse it and say of each such key that it belongs in the main machine's file.
- [x] **CONFIG-056**: If `main.address` is not 1 to 253 letters, digits, dots, colons and hyphens or starts with a hyphen, `main.host_key` is no key by CONFIG-051, `main.calls_this` is `main` or no name by CONFIG-041, `main.port` is not a whole number from 1 to 65535, or `main.account` is no account's name by CONFIG-005, then the config loader shall refuse the file and name the key.
- [x] **CONFIG-057**: Where the file gives a repo, `lab` included, a `skill`, a `prepare` or a `landing`, the loader shall return it with the repo, and None for each that is not given.
- [x] **CONFIG-058**: If a repo's `skill` is not 1 to 64 lower-case letters, digits and single hyphens between them, or its `prepare` or `landing` is not one line of 1 to 300 characters that can be seen, then the loader shall refuse the file and name the key.

## Loading the system file

- [x] **CONFIG-020**: When a program of the package loads its config, the config loader shall read `/etc/lid-homelab/config.toml` and consult no environment variable.
- [x] **CONFIG-021**: If the system config file or the folder holding it does not belong to root, or can be written by its group or by others, then the config loader shall refuse the file and say which of the two is wrong.
- [x] **CONFIG-022**: If the system config file is a symbolic link or is not a regular file, then the config loader shall refuse it.
- [x] **CONFIG-023**: If the system config file does not exist, then the config loader shall say which path it looked for and name the example file.
- [x] **CONFIG-024**: If a config file is larger than 64 KiB, then the config loader shall refuse it.

## Command

- [x] **CONFIG-030**: When `config check` is run on a valid file, the command shall print `ok` and exit with status 0.
- [x] **CONFIG-031**: When `config check` or `config show` is run on a file that is refused or cannot be read, the command shall print each problem on its own line to standard error and exit with status 1.
- [x] **CONFIG-032**: When `config show` is run on a valid file, the command shall print every key with its value and whether the file set it or it is the default.
- [x] **CONFIG-033**: Where `--file` names a file, the `config` command shall judge that file's contents and size by the same rules as the system file, and shall not judge its owner, its mode or its folder.
- [x] **CONFIG-035**: When `bin/lid-homelab` is run directly, it shall load no Python file from the current folder and none that an environment variable points to.
- [x] **CONFIG-036**: If a module of `lid_homelab` is run with `python3 -m`, then it shall run no command.
- [x] **CONFIG-037**: If `bin/lid-homelab` is started by a Python that is not in isolated mode or is older than 3.11, then it shall load nothing of the package, say what is wrong and exit with status 1.
- [x] **CONFIG-034**: The example file `config.example.toml` shall be valid and shall hold every key in the design's key table, those of an example repo included.
