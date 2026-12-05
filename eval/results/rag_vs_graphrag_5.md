# RAG vs GraphRAG: the five questions in full

Basic = traditional RAG (vector search over text chunks). Hybrid = this project's GraphRAG (graph route over the GraphRAG knowledge graph plus computed facts). Same local model (qwen3:4b-instruct) for both. Labels were given by hand (`eval/results/manual_labels.csv`).

## M01 (multihop): Which building is the CSIE department in, and what lies between that building and Keelung Road?

**Reference:** The Fourth Academic Building (T4). The Auditorium and the Research Building (RB) are between T4 and Keelung Road.

**Basic (vector RAG)**: wrong (said CSIE not in data (acronym)), 88 s

> The provided data does not mention the CSIE department or specify which building it is located in. Therefore, there is no information available to determine the location of the CSIE department or what lies between that building and Keelung Road. [Data: Sources (none)].

**Hybrid (GraphRAG, graph route)**: right, 63 s

> The Department of Computer Science and Information Engineering (CSIE) is located in the Fourth Academic Building [14]. Between the Fourth Academic Building and Keelung Road lies the Auditorium and the RB building [114].

## S02 (station): Which YouBike station is nearest to the CSIE department?

**Reference:** CSIE is in the Fourth Academic Building (T4); the nearest station is NTUST(Main Gate), about 90 m away on Keelung Road.

**Basic (vector RAG)**: wrong (said CSIE not in data), 93 s

> The YouBike station nearest to the CSIE (Computer Science and Information Engineering) department is not explicitly identified in the provided data. While the text mentions stations near the EE (Electrical Engineering) and T2 buildings, which are adjacent to CSIE, and notes that the EE building is near the YouBike2.0_Gongguan Park station (station number 500101026), there is no direct reference to the CSIE department or its location. Therefore, based on the available information, it cannot be determined which YouBike station is nearest to the CSIE department. [Data: Sources (19, 20, +more)].

**Hybrid (GraphRAG, graph route)**: right, 147 s

> **Station:** NTUST(Main Gate) station, about 91 m from the Fourth Academic Building, which houses the CSIE department.  
> **Why:** The CSIE department is located in the Fourth Academic Building (building code T4), and the nearest YouBike station to this building is NTUST(Main Gate) station. It is marked on Keelung Road in front of T1 and RB, directly adjacent to the Research Building and First Academic Building. The Main Gate is the nearest campus gate (about 120 m away), and the station is well-connected to key academic areas. In our snapshots, it was often short of bikes at 21:00–23:00, so availability during evening hours may be limited.  
> **Backup:** NTU Cancer Center station (about 201 m from Fourth Academic Building) is the next best option. It is near the Gymnasium and IA, and has a landmark (NTU Cancer Center) close by. However, it was often short of free docks at 15:00–16:00 and had fewer than 3 bikes at 21:00–22:00, making it less reliable during those hours.  
> 
> [Data: Facts (F2); Sources (42)]

## R07 (suitability): I'm in Engineering Building 2 and want a bike at 5:15 pm on a weekday. Which YouBike station should I go to?

**Reference:** NTUST(Side Gate) is the nearest (about 110 m) but usually has fewer than 3 bikes between 17:00 and 18:00, and Gongguan Park (about 135 m) between 16:00 and 18:00. NTUST(Back Gate), about 125 m away outside the Back Gate (Haoyang side) on Alley 68, usually has bikes, so go there.

**Basic (vector RAG)**: wrong (recommends TR(North) station while quoting its 17:00-18:00 shortage), 138 s

> If you are in Engineering Building 2 and want a bike at 5:15 pm on a weekday, the most suitable YouBike station to visit is the NTU Teaching and Research Building(North) station, located near the Main Gate on Keelung Road, approximately 160 meters from the campus gate. This station is within close proximity to Engineering Building 2, about 190 meters away, and is marked on the official campus map. According to the weekday usage pattern, it typically has fewer than 3 bikes at 17:00–18:00, which includes your intended time of 5:15 pm. This information is supported by data from the YouBike 2.0 Taipei real-time API [Data: Sources (58)]. Additionally, another nearby station, NTU Gongguan Car Park (Northwest), is also within reasonable proximity to Engineering Building 2, about 290 meters away, and has a similar pattern of low bike availability during the same time window, though it is less directly accessible [Data: Sources (57)]. For optimal access and availability, the NTU Teaching and Research Building(North) station is the best choice based on location and timing.

**Hybrid (GraphRAG, graph route)**: right (Back Gate; Side Gate flagged as short at 17:00-18:00), 131 s

> **Station:** NTUST(Back Gate) station, about 125 m from Engineering Building 2.  
> **Why:** It is the second nearest station to Engineering Building 2, located outside the Back Gate on Alley 68, near the EE Building and Haoyang Experimental Building. The campus map marks it clearly at the back gate area. In our snapshots between 17:00–18:00 on weekdays, it had a median of 3 bikes and was not short of bikes, unlike the other stations. This makes it more reliable for a 5:15 pm ride.  
> **Backup:** NTUST(Side Gate) station, about 109 m from Engineering Building 2, if you need to go through the Main Gate. However, in our snapshots during 17:00–18:00, it was often short of bikes (fewer than 3), so it is less reliable at that time.  
> 
> [Data: Facts (F2), (F3); Sources (43), (45)]

## M03 (multihop): I live in the 2nd Student Dormitory. Which gate is closest, and what is just outside it?

**Reference:** The Back Gate on Alley 68 (Haoyang side). A YouBike 2.0 station is just outside it, with a GO Station and scooter parking beside the Haoyang Experimental Building.

**Basic (vector RAG)**: right, 114 s

> The closest gate to the 2nd Student Dormitory is the Back Gate (Haoyang side), located on Alley 68 between the 2nd and 3rd Student Dormitories and near the Haoyang Experimental Building [Data: Sources (22, 18, 37)]. Just outside this gate is the Military Base, which is situated behind the campus, next to the graduate student parking lot at Alley 68 and Lane 41 [Data: Sources (18, 37)]. Additionally, the Back Gate (Haoyang side) is adjacent to the YouBike 2.0 station named NTUST(Back Gate) (station number 500101027), which is located outside the gate and near the Haoyang Experimental Building and EE Building [Data: Sources (19, 45)].

**Hybrid (GraphRAG, graph route)**: right, 75 s

> The closest gate to the 2nd Student Dormitory is the Back Gate (Haoyang side), which is about 40 meters away. Just outside this gate is the NTUST(Back Gate) YouBike station, located on Alley 68 near the Haoyang Experimental Building and the Military Base [Data: Facts (F1); Relationships (158, 313); Sources (22, 37)].

## M04 (multihop): Which building stands right at the Back Gate where the YouBike station is, and which units are in it?

**Reference:** The Haoyang Experimental Building, with the Industry-Academia Innovation College and the Taiwan High Speed 3D Printing Research Center.

**Basic (vector RAG)**: right, 110 s

> The Haoyang Experimental Building stands right at the Back Gate where the YouBike station is located. This building is situated at the Back Gate on Alley 68, next to the EE building, and features a YouBike 2.0 station just outside the Back Gate. The units in the Haoyang Experimental Building include the Industry-Academia Innovation College and the Taiwan High Speed 3D Printing Research Center [Data: Sources (16, 18, 45)].

**Hybrid (GraphRAG, graph route)**: partly right (Haoyang right; says the data does not list its units), 130 s

> **Building:** The Haoyang Experimental Building stands right at the Back Gate where the YouBike station is.  
> **Units:** The data does not specify which units (e.g., departments or floors) are in the Haoyang Experimental Building.  
> 
> [Data: Facts (F1), (F3); Sources (132), (394), (395)]
