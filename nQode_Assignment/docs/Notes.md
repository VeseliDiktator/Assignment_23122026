# Donošenje odluka

Odluke, predlog arhitekture i testiranje su izvršene od strane mene, a zatim test slučajevi i provere logike prosleđene AI modelu radi uklapanja u striktan vremenski okvir. 
AI modeli su korišteni pristupom provere njihovih odluka, step by step, a dokumentacija i readme formirani prvo slobodno formiranim formatom i crtežom (fotografisanim sa papira) zatim prosleđeni AI modelu radi formalizacije i manualno pregledani.
Ove beleške pišu se za vreme izrade samog zadatka.

# Okruženje

* IDE: JetBrains PyCharm i JetBrains Fleet
* OS: Linux (Fedora Kinoite)
* AI: Claude Sonet + lokalno trenirani AI baziran na qwen3.8
* Tech Stack: Python 3.15.2

# Skripte

run.sh je interna skripta koja olakšava pokretanje, nije u README jer nije deo službenog rešenja
Pokretanjem ./run.sh --limit <broj_dokumenata_za_prosleđivanje> je najefikasniji način testiranja
./setup.sh je namenjen za ubrzavanje setupa okruženja,
