RMS del cambio en la ventana principal, media de 60 bloques, en mHz.

Rampa, ruido gaussiano

| Condición | Cruces 50 | Cruces 60 | Hann 50 | Hann 60 | IpDFT 50 | IpDFT 60 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fluctuación 1 µs | 3,13 | 4,13 | 0,18 | 0,29 | 0,12 | 0,14 |
| Fluctuación 10 µs | 29,8 | 41,3 | 1,78 | 2,86 | 1,25 | 1,43 |
| Deriva +10 ppm | 7,68 | 7,87 | 0,49 | 0,59 | 0,49 | 0,59 |
| Deriva +100 ppm | 54,3 | 60,3 | 4,88 | 5,88 | 4,87 | 5,87 |
| Deriva −100 ppm | 54,8 | 61,9 | 4,88 | 5,88 | 4,87 | 5,87 |
| Recorte 0,9 pu | 0 | 0 | 1,45 | 1,63 | 1,33 | 1,21 |
| Recorte 0,7 pu | 0 | 0 | 5,01 | 5,38 | 2,13 | 1,91 |
| 12 bits | 2,93 | 3,41 | 0,19 | 0,23 | 0,14 | 0,12 |
| 8 bits | 50,6 | 52,6 | 3,10 | 3,98 | 2,18 | 2,02 |
| Pérdida 1 %, `hold` | 19,3 | 24,2 | 1,95 | 3,00 | 1,21 | 1,45 |
| Pérdida 1 %, `linear` | 26,7 | 33,3 | 6,83 | 8,19 | 1,94 | 1,91 |
| Solo retardo de `linear` | 26,0 | 32,1 | 6,80 | 8,16 | 1,89 | 1,89 |
| Canal perdido 20 ms en el evento, `hold` | 5 000 | 5 500 | 745 | 699 | 301 | 179 |
| Canal perdido 20 ms desde +100 ms, `hold` | 4 988 | 5 504 | 704 | 658 | 601 | 601 |
| Combinada, `hold` | 66,1 | 82,4 | 5,76 | 7,48 | 5,41 | 6,33 |

Rampa, 60 Hz, ruido AR(1) y agrupado

| Condición | Cruces, AR(1) | Cruces, agrupado | Hann, AR(1) | Hann, agrupado | IpDFT, AR(1) | IpDFT, agrupado |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fluctuación 1 µs | 4,28 | 4,07 | 0,29 | 0,29 | 0,14 | 0,14 |
| Fluctuación 10 µs | 41,4 | 48,5 | 2,86 | 2,86 | 1,43 | 1,43 |
| Deriva +10 ppm | 2,98 | 10,7 | 0,59 | 0,59 | 0,59 | 0,59 |
| Deriva +100 ppm | 18,1 | 272 | 5,91 | 5,88 | 5,87 | 5,86 |
| Deriva −100 ppm | 18,1 | 276 | 5,91 | 5,88 | 5,87 | 5,87 |
| Recorte 0,9 pu | 0 | 0 | 2,46 | 1,58 | 4,38 | 1,20 |
| Recorte 0,7 pu | 0 | 0 | 8,20 | 5,58 | 6,82 | 1,91 |
| 12 bits | 3,32 | 3,22 | 0,24 | 0,24 | 0,13 | 0,12 |
| 8 bits | 47,6 | 57,3 | 3,84 | 4,06 | 1,96 | 2,16 |
| Pérdida 1 %, `hold` | 23,6 | 23,9 | 2,90 | 2,99 | 1,42 | 1,51 |
| Pérdida 1 %, `linear` | 39,6 | 90,4 | 8,99 | 8,21 | 2,20 | 1,95 |
| Solo retardo de `linear` | 39,5 | 90,0 | 8,99 | 8,16 | 2,20 | 1,88 |
| Canal perdido 20 ms en el evento, `hold` | 5 498 | 5 502 | 698 | 698 | 179 | 180 |
| Canal perdido 20 ms desde +100 ms, `hold` | 5 506 | 5 504 | 660 | 660 | 600 | 601 |
| Combinada, `hold` | 56,8 | 302 | 7,72 | 7,45 | 7,68 | 6,44 |

Evento compuesto, ruido gaussiano

| Condición | Cruces 50 | Cruces 60 | Hann 50 | Hann 60 | IpDFT 50 | IpDFT 60 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fluctuación 1 µs | 8,98 | 9,19 | 3,33 | 4,40 | 0,83 | 0,82 |
| Fluctuación 10 µs | 44,6 | 60,1 | 4,33 | 5,97 | 1,59 | 1,71 |
| Deriva +10 ppm | 14,4 | 25,0 | 0,51 | 0,63 | 0,49 | 0,59 |
| Deriva +100 ppm | 113 | 139 | 5,14 | 6,26 | 4,88 | 5,89 |
| Deriva −100 ppm | 119 | 141 | 7,93 | 10,1 | 4,81 | 5,76 |
| Recorte 0,9 pu | 0 | 0 | 17,4 | 19,1 | 3,28 | 3,36 |
| Recorte 0,7 pu | 0,01 | 0,02 | 68,0 | 73,2 | 19,8 | 19,7 |
| 12 bits | 5,78 | 11,4 | 0,25 | 0,33 | 0,17 | 0,16 |
| 8 bits | 118 | 129 | 4,04 | 5,30 | 2,65 | 2,82 |
| Pérdida 1 %, `hold` | 16,8 | 26,9 | 2,04 | 3,07 | 1,27 | 1,46 |
| Pérdida 1 %, `linear` | 545 | 659 | 59,7 | 78,4 | 13,1 | 12,8 |
| Solo retardo de `linear` | 545 | 659 | 59,8 | 78,5 | 13,1 | 12,8 |
| Canal perdido 20 ms en el evento, `hold` | 5 875 | 6 673 | 1 470 | 1 175 | 113 | 96,5 |
| Canal perdido 20 ms desde +100 ms, `hold` | 4 988 | 5 488 | 707 | 685 | 599 | 596 |
| Combinada, `hold` | 124 | 151 | 18,1 | 20,3 | 5,62 | 6,31 |

Evento compuesto, 60 Hz, ruido AR(1) y agrupado

| Condición | Cruces, AR(1) | Cruces, agrupado | Hann, AR(1) | Hann, agrupado | IpDFT, AR(1) | IpDFT, agrupado |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fluctuación 1 µs | 11,8 | 9,02 | 4,40 | 4,40 | 0,82 | 0,82 |
| Fluctuación 10 µs | 65,1 | 58,3 | 5,97 | 5,97 | 1,71 | 1,71 |
| Deriva +10 ppm | 14,0 | 18,7 | 0,63 | 0,63 | 0,59 | 0,59 |
| Deriva +100 ppm | 106 | 112 | 6,32 | 6,26 | 5,90 | 5,89 |
| Deriva −100 ppm | 104 | 111 | 10,1 | 10,1 | 5,77 | 5,76 |
| Recorte 0,9 pu | 0 | 0 | 18,8 | 19,1 | 3,61 | 3,39 |
| Recorte 0,7 pu | 0,01 | 0,01 | 72,7 | 73,2 | 20,0 | 20,0 |
| 12 bits | 9,23 | 12,2 | 0,33 | 0,34 | 0,16 | 0,16 |
| 8 bits | 130 | 127 | 4,46 | 5,00 | 2,34 | 2,45 |
| Pérdida 1 %, `hold` | 27,2 | 26,9 | 2,90 | 3,16 | 1,37 | 1,49 |
| Pérdida 1 %, `linear` | 661 | 659 | 78,4 | 78,4 | 12,9 | 12,8 |
| Solo retardo de `linear` | 661 | 659 | 78,5 | 78,5 | 12,9 | 12,8 |
| Canal perdido 20 ms en el evento, `hold` | 6 676 | 6 677 | 1 174 | 1 175 | 96,4 | 97,0 |
| Canal perdido 20 ms desde +100 ms, `hold` | 5 487 | 5 490 | 687 | 685 | 595 | 596 |
| Combinada, `hold` | 130 | 129 | 19,9 | 20,4 | 6,46 | 6,41 |
