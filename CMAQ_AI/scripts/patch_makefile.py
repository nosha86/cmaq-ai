#!/usr/bin/env python3
"""Append native objects/libs to a generated CMAQ final link recipe, not compiler flags."""
import argparse,pathlib,re
p=argparse.ArgumentParser();p.add_argument('makefile',type=pathlib.Path);p.add_argument('native',type=pathlib.Path);p.add_argument('--apply',action='store_true');a=p.parse_args();f=a.makefile;d=a.native.resolve();s=f.read_text();lines=s.splitlines(True)
if 'libcmaq_ai' in s or '-lcmaq_ai' in s:raise SystemExit('Already integrated')
if any(c.isspace() for c in str(d)):raise SystemExit('Use paths without spaces')
for name in ['ai_hooks.o','libcmaq_ai.so']:
 if not (d/name).is_file():raise SystemExit(f'Missing {d/name}')
# Generated Makefiles vary. Refuse ambiguous or multi-line recipes instead of guessing.
ids=[i for i,l in enumerate(lines) if l.startswith('\t') and re.search(r'\$\((?:FC|F90|F_COMPILER|LD|LINKER)\)',l) and re.search(r'(?:\$\((?:LIBS|LIBRARIES)\))',l) and re.search(r'\s-o\s',l) and not re.search(r'\s-c\s',l) and not l.rstrip().endswith('\\')]
if len(ids)!=1:raise SystemExit('Could not identify unique final link recipe. Follow manual instructions in README.')
i=ids[0];old=lines[i].rstrip('\n');lines[i]=old+f' {d}/ai_hooks.o -L{d} -lcmaq_ai -Wl,-rpath,{d}\n';print('OLD:',old,'\nNEW:',lines[i].rstrip())
if a.apply:
 b=f.with_name(f.name+'.cmaq_ai_original');
 if b.exists():raise SystemExit('Backup exists')
 b.write_text(s);f.write_text(''.join(lines))
