# Smart Warehouse Robot Simulator - Results

## Question
How does using multiple robots affect delivery performance?

## Settings
10 minutes, 6 orders/minute, 3 packing stations, 6 rack columns, pick and drop 3 s each, 15% express orders, battery 300 cells, charging 8 cells/s.
Average of 3 random seeds (7, 8, 9). Both strategies receive identical orders.

| Robots | Avg delivery FIFO (s) | Avg delivery Smart (s) | Orders/hour FIFO | Orders/hour Smart | Utilization Smart (%) |
|---|---|---|---|---|---|
| 1 | 248.2 | 239.9 | 74.0 | 84.0 | 87.8 |
| 2 | 168.9 | 159.8 | 150.0 | 158.0 | 87.4 |
| 3 | 92.3 | 86.3 | 232.0 | 234.0 | 85.8 |
| 4 | 48.4 | 45.0 | 270.0 | 274.0 | 74.4 |
| 5 | 35.6 | 34.0 | 284.0 | 284.0 | 59.2 |
| 6 | 31.8 | 29.3 | 284.0 | 284.0 | 47.3 |
| 7 | 30.2 | 27.2 | 288.0 | 286.0 | 38.1 |
| 8 | 29.3 | 26.4 | 286.0 | 288.0 | 32.0 |
| 9 | 29.7 | 25.7 | 284.0 | 288.0 | 27.3 |
| 10 | 29.8 | 25.1 | 284.0 | 288.0 | 23.8 |
| 11 | 29.7 | 24.9 | 286.0 | 288.0 | 21.4 |
| 12 | 30.0 | 24.8 | 286.0 | 288.0 | 19.6 |

## Conclusion
- Going from 1 to about 5 robots cuts delivery time sharply and raises throughput.
- Beyond about 5 robots, throughput stays flat because it is limited by order arrivals, not by robots.
  Extra robots mostly sit idle.
- Smart (Shortest Job) gave a lower average delivery time than FIFO at every fleet size tested.

## Limitations
One item per order, unlimited stock, no breakdowns, assumed (not measured) order rates.
Robots return to their dock before taking a new order. Unfinished orders count with elapsed time.
