# C111-AVAIL: osservazioni di disponibilità

Il registro in memoria riusa Profile e Capability di MP-CORE. Conserva per chiave esatta stato, istante UTC dell’osservazione, fonte, versione osservata, permessi e limiti. Una chiave senza osservazioni restituisce None; UNKNOWN è invece un’osservazione che dichiara incertezza.

ABSENT indica funzionalità assente; DENIED indica accesso negato; SUSPENDED una sospensione; TEMPORARILY_UNAVAILABLE indisponibilità temporanea; AVAILABLE un riscontro positivo nel perimetro della fonte. Il registro non deduce stati da errori, date pubblicate, profili o capacità adiacenti. L’ultima osservazione non garantisce disponibilità corrente. Le osservazioni tardive non cancellano quelle più recenti e un conflitto allo stesso istante è esplicito.

Nessuna variazione al registry di binding, ai permessi effettivi o ai trasporti. Non importare automaticamente dati #111 come stato in tempo reale: una lettura positiva non certifica scritture. Conservare solo riferimenti e descrizioni oscurate, mai credenziali o payload privati. Persistenza e osservazioni operative appartengono alle unità successive.
