# Automatski testovi — Obaveze (laptop)

Testovi otvaraju aplikaciju u pravom pregledaču (Chromium, ekran 1536×870 kao laptop sa uvećanjem 125%), sa praznim podacima, i prolaze kroz stvarne tokove rada. Koriste se samo izmišljeni podaci.

## Pravilo

Nijedna verzija ne ide na GitHub dok svi testovi ne prođu. Kad se pronađe greška, dobija svoj test, da se ista greška ne bi vratila.

## Pokretanje

```
pip install playwright
python -m playwright install chromium
python tests/run_tests.py            # svi testovi
python tests/run_tests.py sastan     # samo testovi čije ime sadrži "sastan"
```

Na kraju se ispisuje „N/N testova prošlo“. Ako bilo koji test padne, izlazni kod je 1. Test pada i kad aplikacija u toku rada prijavi JavaScript grešku.

## Šta se provjerava

| Test | Šta provjerava |
|---|---|
| new_install_opens_my_week | Nova instalacija se otvara na Mojoj nedjelji, prazno stanje, nema Pregleda |
| all_screens_render | Svi ekrani, priprema, zapisnik i vođenje uživo se otvaraju bez greške |
| old_data_without_new_fields_loads | Stari zapisi (bez novih polja, stari ključ) se učitavaju; stari zaključak se pretvara u listu |
| backup_roundtrip | Backup → potvrda → vraćanje daje identične podatke |
| offline_start_and_use | Aplikacija se pokreće bez interneta (service worker) |
| company_proxy_does_not_serve_old_version | Proksi na poslovnoj mreži koji drži stari index.html i stari sw.js (i kad ignoriše upit u adresi) ne vraća stariju verziju; novija verzija sa mreže i dalje stiže |
| quick_add_mine_and_complete | Brzi unos pravi moju obavezu sa rokom; kružić završava sa datumom; realizacija se ažurira |
| delegate_with_channel_and_follow_up | Delegiranje sa načinom (telefon/mail) i datumom; završavanje kružićem |
| ivan_variants_count_as_mine | „Ivan“ i „Ivan Lero“ su moje obaveze, „Ivan Marković“ je delegirano |
| private_is_separate | Privatno se ne vidi u Mojoj nedjelji, vidi se u svom tabu |
| pinned_item_stays_visible_next_week | Ručno uzeta nezavršena obaveza ne nestaje u novoj nedjelji |
| week_list_most_overdue_first | Lista obaveza: prvo ono što najviše kasni, pa po roku |
| close_week_snapshot_and_report | Zatvaranje nedjelje (Završeno / Sljedeća / Novi rok / Otkaži), zapis se ne mijenja naknadno, PDF se na laptopu preuzima, prenesene stavke na vrhu nove nedjelje |
| week_layout_calm | Red delegiranja pokazuje ko i kako, broj zatvorenih sastanaka, „Zatvori nedjelju“ istaknuto tek od petka |
| move_my_obligation_to_meeting | Moja obaveza na sastanku: ishod „Prebačeno u temu“ (nije otkazano, ne ulazi u realizaciju); brisanje teme vraća obavezu; delegirana ostaje follow-up |
| delete_meeting_or_series_with_moved_topic | Brisanje sastanka (samo neobrađene teme) ili serije sa temama na čekanju nudi vraćanje premještenih obaveza; sastanak sa zapisom se ne briše |
| kpi_and_detail_open | Pokazatelji su prisutni (bez ukinutog), detalj se otvara sa stavkama |
| live_meeting_flow | Tema → diskusija → zaključci i zadaci kao jedna lista (1.1, 1.2), dodjela odgovornog, uklanjanje |
| live_reorder_conclusions | Promjena redoslijeda zaključaka uživo (dugmad i Alt+Shift+↑/↓); brojevi, zadatak i zapisnik prate |
| live_followup_attendance_finish | Uživo: „Na redu“/„Preskočeno“, follow-up završen iz vođenja, prisustvo upisano u zapisnik, ponuda zapisnika posle završavanja |
| live_draft_due_is_a_fixed_date | „Sjutra“/„7 dana“ u nacrtu postaje konkretan datum koji se ne pomjera narednih dana |
| forward_conclusion_to_other_meeting | Zaključak se prosljeđuje kao tema drugog sastanka (zakazanog ili novog ad hoc), iz vođenja uživo i sa zatvorenog sastanka; zapisnik izvornog sastanka pokazuje gdje je proslijeđen |
| minutes_pdf_and_mail_text | Tekst zapisnika po tačkama bez duplikata, prisutni bez duplog „Ivan“, PDF |
| minutes_compact_and_complete | Zapisnik: opciona polja na klik i sama se čuvaju, prazna tema „Nije razmatrano.“, sljedeći sastanak, ti nijesi podrazumijevani primalac; PDF u fontu Source Sans 3 |
| minutes_open_obligations_from_earlier_terms | Zapisnik: otvorene obaveze iz ranijih termina serije na dan sastanka (dospjele sa kašnjenjem i nedospjele), bez završenih i premještenih; uključivanje/isključivanje se pamti i važi za PDF |
| send_minutes_prepares_mail | Slanje zapisnika priprema mail i pamti adresu |
| carried_topic_keeps_links | Prenesena tema zadržava vezu sa obavezom |
| preparation_shows_open_items_per_person | Priprema prikazuje otvoreno po učesniku; „→ na agendu“ pravi povezanu temu (blok „Za follow-up“) |
| meeting_screen_by_phase | Ekran sastanka: glavno dugme po fazi (priprema / održan / zatvoren), dodavanje teme u agendi, akcija sa prošlog sastanka prikazana jednom |
| meetings_list_shows_state | Lista sastanaka: stanje u redu (agenda / održan, nije zatvoren / zatvoren), datum kao naslov u seriji, Ad hoc odmah ispod „Svi“ |
| calendar_ics_import_export | Outlook pozivnica (.ics) postaje sastanak prave serije sa vremenom i učesnicima; ponovni uvoz ažurira; „Pozivnica u Outlooku“: .ics, link za web, kopirane adrese |
| meeting_materials_from_computer | Fajlovi sa računara uz temu i sastanak: otvaranje (PDF u prozoru, Office kao kopija), vidljivi uživo, „Lista materijala — fajlovi nijesu uključeni“, upozorenje pri slanju i u Backupu, „Ponovo poveži“ zadržava zapis |
| calendar_ics_time_zones | Uvoz: UTC, Outlook VTIMEZONE (zima/ljeto), IANA zona; nepoznata zona prijavljena |
| calendar_ics_recurring_and_moved | Uvoz: sljedeći termin ponavljajuće serije, pomjereni termin ažurira isti sastanak, otkazani prijavljen, nepodržano pravilo prijavljeno |
| series_carries_topics_to_next_term | Teme „prenosi se“ dolaze na novi termin serije ma kako je napravljen; postojeći termin ih preuzima jednim klikom; zatvaranje ih šalje na već zakazan sljedeći termin |
| conclusions_without_deadline_list | Kartica „Zadaci bez roka“: samo zaključci koji vise; dodjela odgovornog, prosljeđivanje i „odluka, ne prati se“ ih skidaju sa liste; označene se mogu vratiti |
| search_rule_and_held_by_month | Pretraga bez obzira na č/ć/š/ž/đ i redoslijed riječi; sastanci po temama i zaključcima; završene akcije na zahtjev; održani po mjesecima |
| global_search | Jedinstvena pretraga (meni i Ctrl+K): obaveze i završene, sastanci, teme, diskusija, zaključci, arhivirane beleške, materijali; grupe, filteri vrste i perioda, Enter i klik otvaraju; pokvaren zapis ne ruši pretragu; filter bez kucanja daje spisak (npr. Zaključci + 7 dana); obaveze: kasne, pa najbliži rok, završene na kraju |
| search_jumps_to_place_and_back | Rezultat vodi na tačnu temu/zaključak (skrol + zeleno isticanje); „← Nazad na rezultate“ i Esc čuvaju pojam, filtere i izbor; projekat se otvara; „Nedavno otvarano“ |
| close_with_next_step | Završavanje sa „Šta dalje“: dorada (ostaje otvoreno, novi rok, istorija, oznaka u listi), sljedeći korak (povezana nova obaveza), na sastanak (tema sa ishodom) |
| obligations_menu_mine_and_followup | „Obaveze“ umjesto „Akcije“, podmeni Moje / Follow-up (bez Sve), broj koje kasne |
| reminders_leave_no_trace | Podsjetnik: moj, sa danom; odrađen se briše (Poništi), ne računa se kao obaveza; može se pretvoriti u obavezu |
| one_on_one_series | Serija „jedan na jedan“ sa osobom: njene otvorene obaveze odasvud, zadaci bez odgovornog sa naših razgovora, šta ja dugujem, hronologija razgovora |
| carried_topic_shows_earlier_terms | Prenesena tema ima sklopljen blok „Ranije“ (diskusija, ishodi, moje bilješke sa ranijih termina), van zapisnika; zatvoreni zapisnici u pretrazi kao „Zapisnici“, otvaraju se na temi |
| outcome_decision_or_task | Ishod teme je Odluka ili Zadatak; zadatak može čekati odgovornog; stari zaključci kao odluka i na listi dok se ne razvrstaju; zapisnik grupiše Odluke/Zadatke |
| private_notes_stay_private | „Moje bilješke“ na temi: vidljive na ekranu sastanka, uživo i u pretrazi; nikad u zapisniku, PDF podacima, tekstu, pozivnici ni dijeljenju |
| finished_items_folded | Završene stavke nisu precrtane u listi; red „✓ N završeno“ ih otvara |
| sidebar_series_submenu_toggles | Podmeni Sastanci se otvara, sklapa i zatvara na drugom ekranu |
| sidebar_tools_and_counts | Backup, Istorija i Osobe dostupni iz lijevog menija; broj crven kad nešto kasni, sa objašnjenjem; podsjetnik za backup |
| print_minutes_hides_edit_buttons | Pri štampi zapisnika ne vide se dugmad „Ispravi“ |

## GitHub

`.github/workflows/testovi.yml` pokreće testove na svaki push i prikazuje zeleni ili crveni znak uz commit. Objavljivanje na GitHub Pages ide kao i do sada, nezavisno od testova.
