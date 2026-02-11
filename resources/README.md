# Learning Resources

A curated collection of books, papers, and online resources for systems learning.

## Primary Textbooks

### Operating Systems
- **Operating Systems: Three Easy Pieces (OSTEP)**
  - Authors: Remzi H. Arpaci-Dusseau and Andrea C. Arpaci-Dusseau
  - Free online: https://pages.cs.wisc.edu/~remzi/OSTEP/
  - Covers virtualization, concurrency, and persistence
  - Excellent balance of theory and practical examples

### Networking
- **TCP/IP Illustrated, Volume 1: The Protocols (2nd Edition)**
  - Author: Kevin R. Fall and W. Richard Stevens
  - Definitive reference for TCP/IP protocol suite
  - Deep packet-level analysis

- **Computer Networking: A Top-Down Approach (8th Edition)**
  - Authors: James Kurose and Keith Ross
  - Great for conceptual understanding
  - Application-layer first approach

### Databases
- **Database Internals: A Deep Dive into How Distributed Data Systems Work**
  - Author: Alex Petrov
  - Covers storage engines, B-trees, LSM-trees
  - Modern perspective on database architecture

- **Designing Data-Intensive Applications (DDIA)**
  - Author: Martin Kleppmann
  - Bridges databases and distributed systems
  - Essential for understanding modern data systems

### Distributed Systems
- **Distributed Systems (3rd Edition)**
  - Authors: Maarten van Steen and Andrew S. Tanenbaum
  - Free online: https://www.distributed-systems.net/
  - Comprehensive coverage of distributed concepts

## Classic Papers

### Operating Systems
1. "The UNIX Time-Sharing System" - Ritchie & Thompson (1974)
2. "Monitors: An Operating System Structuring Concept" - Hoare (1974)
3. "The Design and Implementation of a Log-Structured File System" - Rosenblum & Ousterhout (1992)

### Networking
1. "A Protocol for Packet Network Intercommunication" - Cerf & Kahn (1974)
2. "Congestion Avoidance and Control" - Jacobson (1988)
3. "The Design Philosophy of the DARPA Internet Protocols" - Clark (1988)

### Databases
1. "A Relational Model of Data for Large Shared Data Banks" - Codd (1970)
2. "The Log-Structured Merge-Tree (LSM-Tree)" - O'Neil et al. (1996)
3. "ARIES: A Transaction Recovery Method" - Mohan et al. (1992)
4. "Architecture of a Database System" - Hellerstein, Stonebraker, Hamilton (2007)

### Distributed Systems
1. "Time, Clocks, and the Ordering of Events in a Distributed System" - Lamport (1978)
2. "The Part-Time Parliament" (Paxos) - Lamport (1998)
3. "In Search of an Understandable Consensus Algorithm" (Raft) - Ongaro & Ousterhout (2014)
4. "Dynamo: Amazon's Highly Available Key-value Store" - DeCandia et al. (2007)
5. "MapReduce: Simplified Data Processing on Large Clusters" - Dean & Ghemawat (2004)
6. "The Google File System" - Ghemawat, Gobioff, Leung (2003)
7. "Bigtable: A Distributed Storage System for Structured Data" - Chang et al. (2006)
8. "CAP Twelve Years Later: How the 'Rules' Have Changed" - Brewer (2012)

## Online Courses

### Operating Systems
- MIT 6.828: Operating System Engineering
  - https://pdos.csail.mit.edu/6.828/
  - Hands-on xv6 implementation

- Berkeley CS162: Operating Systems
  - https://cs162.org/
  - PintOS project

### Networking
- Stanford CS144: Introduction to Computer Networking
  - https://cs144.github.io/
  - Build your own TCP implementation

### Databases
- CMU 15-445: Database Systems
  - https://15445.courses.cs.cmu.edu/
  - Andy Pavlo's excellent course
  - BusTub project

- CMU 15-721: Advanced Database Systems
  - https://15721.courses.cs.cmu.edu/
  - Covers modern database research

### Distributed Systems
- MIT 6.824: Distributed Systems
  - https://pdos.csail.mit.edu/6.824/
  - Labs: MapReduce, Raft, KV store

## Blogs and Articles

### Operating Systems
- LWN.net - Linux kernel development news
- Julia Evans' blog - Accessible systems explanations

### Databases
- Use The Index, Luke - SQL indexing explained
- The Morning Paper - Research paper summaries (archived)

### Distributed Systems
- Aphyr's Jepsen analyses - Distributed systems testing
- The Paper Trail - Distributed systems concepts
- Marc Brooker's blog - AWS distributed systems insights

## Tools for Learning

### Visualization
- https://www.cs.usfca.edu/~galles/visualization/ - Data structure visualizations
- https://raft.github.io/ - Raft consensus visualization

### Practice
- https://fly.io/dist-sys/ - Distributed systems challenges (Gossip Glomers)
- https://adventofcode.com/ - General programming practice

### Simulation
- Wireshark - Network protocol analysis
- strace/dtrace - System call tracing
- perf - Linux performance analysis

## Reading Order Recommendation

### Phase 1: Foundations (Weeks 1-8)
1. OSTEP Chapters 1-32 (Virtualization, Concurrency)
2. Kurose & Ross Chapters 1-3 (Networking fundamentals)
3. DDIA Chapters 1-2 (Data systems overview)

### Phase 2: Core Systems (Weeks 9-16)
1. OSTEP Chapters 33-44 (Persistence)
2. TCP/IP Illustrated Chapters 1-24
3. Database Internals Part 1 (Storage)
4. DDIA Chapters 3-4 (Storage, Encoding)

### Phase 3: Distribution (Weeks 17-24)
1. DDIA Chapters 5-9 (Replication, Partitioning, Transactions)
2. Database Internals Part 2 (Distributed)
3. DDIA Chapters 10-12 (Batch, Stream, Future)
4. Selected papers from the classics list

### Phase 4: Integration (Weeks 25-30)
1. System design case studies
2. Review and connect concepts
3. Build a capstone project
